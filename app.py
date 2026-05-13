from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from models import db, User, Task, Submission
from github_client import GitHubClient
from workflow_generator import WorkflowGenerator
from config import Config
import requests
import json
import uuid
import time

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# GitHub OAuth конфигурация
GITHUB_AUTH_URL = 'https://github.com/login/oauth/authorize'
GITHUB_TOKEN_URL = 'https://github.com/login/oauth/access_token'
GITHUB_API_URL = 'https://api.github.com/user'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Создание таблиц БД
with app.app_context():
    db.create_all()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login')
def login():
    # Перенаправление на GitHub OAuth
    redirect_uri = url_for('github_callback', _external=True)
    # Для создания/изменения workflow-файлов в репозитории GitHub требует scope "workflow".
    # Без него API может возвращать 404 (GitHub маскирует недостаток прав на приватные репозитории).
    return redirect(
        f'{GITHUB_AUTH_URL}?client_id={app.config["GITHUB_CLIENT_ID"]}&redirect_uri={redirect_uri}&scope=repo,workflow,user'
    )

@app.route('/login/github/callback')
def github_callback():
    code = request.args.get('code')
    if not code:
        flash('Ошибка авторизации', 'error')
        return redirect(url_for('index'))
    
    # Обмен кода на токен
    response = requests.post(
        GITHUB_TOKEN_URL,
        headers={'Accept': 'application/json'},
        data={
            'client_id': app.config['GITHUB_CLIENT_ID'],
            'client_secret': app.config['GITHUB_CLIENT_SECRET'],
            'code': code
        }
    )
    
    if response.status_code != 200:
        flash('Ошибка получения токена', 'error')
        return redirect(url_for('index'))
    
    token_data = response.json()
    access_token = token_data.get('access_token')
    
    # Получение информации о пользователе
    user_response = requests.get(
        GITHUB_API_URL,
        headers={'Authorization': f'Bearer {access_token}'}
    )
    
    if user_response.status_code != 200:
        flash('Ошибка получения данных пользователя', 'error')
        return redirect(url_for('index'))
    
    user_data = user_response.json()
    
    # Поиск или создание пользователя
    user = User.query.filter_by(github_id=str(user_data['id'])).first()
    if not user:
        # Первый пользователь становится преподавателем
        is_teacher = User.query.count() == 0
        user = User(
            github_id=str(user_data['id']),
            github_username=user_data['login'],
            avatar_url=user_data.get('avatar_url'),
            access_token=access_token,
            is_teacher=is_teacher
        )
        db.session.add(user)
    else:
        user.access_token = access_token
    
    db.session.commit()
    login_user(user)
    
    flash(f'Добро пожаловать, {user.github_username}!', 'success')
    return redirect(url_for('tasks_list'))

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

@app.route('/tasks')
@login_required
def tasks_list():
    if current_user.is_teacher:
        tasks = Task.query.filter_by(author_id=current_user.id).all()
    else:
        # Студенты видят все задания, но могут отправлять решения
        tasks = Task.query.all()
    return render_template('tasks.html', tasks=tasks)

@app.route('/task/create', methods=['GET', 'POST'])
@login_required
def create_task():
    if not current_user.is_teacher:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('tasks_list'))
    
    if request.method == 'POST':
        title = request.form.get('title')
        description = request.form.get('description')
        language = request.form.get('language')
        language_version = request.form.get('language_version')
        test_type = request.form.get('test_type')
        
        # Сбор тестовых данных в зависимости от типа
        test_config = {}
        
        if test_type == 'io':
            inputs = request.form.getlist('test_input[]')
            outputs = request.form.getlist('test_output[]')
            test_cases = [{'input': inp, 'expected_output': out} for inp, out in zip(inputs, outputs) if inp and out]
            test_config = {'test_cases': test_cases}
        
        elif test_type == 'function':
            function_name = request.form.get('function_name')
            args_list = request.form.getlist('test_args[]')
            expected_list = request.form.getlist('test_expected[]')
            test_cases = [{'args': args, 'expected': exp} for args, exp in zip(args_list, expected_list) if args and exp]
            test_config = {
                'function_name': function_name,
                'test_cases': test_cases
            }
        
        elif test_type == 'style':
            lint_rules = request.form.getlist('lint_rules[]')
            test_config = {'lint_rules': lint_rules}
        
        # Генерация репозитория и workflow
        try:
            # Базовый репозиторий задания создаётся в организации и принадлежит преподавателю/сервису,
            # поэтому используем PAT из конфигурации (а не OAuth-токен преподавателя).
            github_client = GitHubClient(app.config['GITHUB_ACCESS_TOKEN'])
            repo_name = f"autocheck-{title.lower().replace(' ', '-')}-{uuid.uuid4().hex[:8]}"
            print(repo_name)
            # Создание репозитория
            # Репозитории заданий делаем публичными, чтобы студенты могли форкать без дополнительных прав.
            repo = github_client.create_repository(
                repo_name=repo_name,
                description=title,
                private=False,
            )
            print(repo.full_name, repo_name)

            # Отладочная информация
            print(f"\n=== СОЗДАН РЕПОЗИТОРИЙ ===")
            print(f"Полное имя: {repo.full_name}")
            print(f"URL: {repo.html_url}")
            print(f"===========================\n")

            # В create_repository() уже есть ожидание готовности репозитория/ветки.

            
            # Генерация workflow
            workflow = None  # ИНИЦИАЛИЗИРУЕМ ПЕРЕМЕННУЮ ЗАРАНЕЕ

            if test_type == 'io':
                workflow = WorkflowGenerator.generate_io_workflow(
                    language, language_version, test_config['test_cases']
                )
            elif test_type == 'function':
                workflow = WorkflowGenerator.generate_function_workflow(
                    language, language_version, 
                    test_config['function_name'], 
                    test_config['test_cases']
                )
            elif test_type == 'style':
                workflow = WorkflowGenerator.generate_style_workflow(
                    language, test_config.get('lint_rules', [])
                )
            else:
                # Если тип не распознан, создаем простой workflow по умолчанию
                workflow = WorkflowGenerator.generate_io_workflow(
                    language, language_version, []
                )
                current_app.logger.warning(f"Неизвестный тип теста: {test_type}, использован workflow по умолчанию")

            # Проверяем, что workflow создан
            if not workflow:
                raise Exception("Не удалось сгенерировать workflow для проверки")

            # Создаем файлы (один раз)
            github_client.create_file(repo, '.github/workflows/check.yml', workflow, 'Add auto-check workflow')

            readme = WorkflowGenerator.generate_readme(title, description, language)
            github_client.create_file(repo, 'README.md', readme, 'Add README')

            solution_templates = {
                'python': '# Ваше решение здесь\n\ndef main():\n    pass\n\nif __name__ == "__main__":\n    main()',
                'javascript': '// Ваше решение здесь\n\nfunction main() {\n    // Ваш код\n}\n\nmodule.exports = { main };',
                'java': 'public class Solution {\n    public static void main(String[] args) {\n        // Ваше решение\n    }\n}',
            }
            solution_content = solution_templates.get(language, '# Ваше решение здесь')
            solution_path = (
                'solution.py' if language == 'python' else
                'solution.js' if language == 'javascript' else
                'Solution.java' if language == 'java' else
                'solution.py'
            )
            github_client.create_file(repo, solution_path, solution_content, 'Add solution template')
            
            # Сохранение задания в БД
            task = Task(
                title=title,
                description=description,
                language=language,
                language_version=language_version,
                test_type=test_type,
                author_id=current_user.id,
                repo_name=repo_name,
                repo_url=repo.html_url
            )
            task.set_test_config(test_config)
            db.session.add(task)
            db.session.commit()
            
            flash(f'Задание "{title}" успешно создано! Репозиторий: {repo.html_url}', 'success')
            return redirect(url_for('task_detail', task_id=task.id))
            
        except Exception as e:
            flash(f'Ошибка при создании задания: {str(e)}', 'error')
            return redirect(url_for('create_task'))
    
    return render_template('create_task.html')

@app.route('/task/<int:task_id>')
@login_required
def task_detail(task_id):
    task = Task.query.get_or_404(task_id)
    
    # Если студент, создаем/получаем его репозиторий
    student_repo_url = None
    submission = None
    
    if not current_user.is_teacher:
        submission = Submission.query.filter_by(
            task_id=task.id, 
            student_github_username=current_user.github_username
        ).first()
        
        if submission:
            student_repo_url = submission.student_repo_url
    
    # Получение результатов проверки из GitHub
    # Важно: сейчас задача хранит repo_name (имя репозитория преподавателя).
    # Студент же пушит в СВОЙ репозиторий (fork/копию/репо, к которому его добавили).
    # Поэтому студенту показываем workflow-runs именно его репозитория, если он известен.
    github_client = GitHubClient(app.config['GITHUB_ACCESS_TOKEN'])
    workflow_runs = []

    try:
        if not current_user.is_teacher and submission and submission.student_repo_url:
            # submission.student_repo_url = https://github.com/<org>/<repo>
            full_name = submission.student_repo_url.replace('https://github.com/', '').strip('/')
            repo = github_client.g.get_repo(full_name)
        else:
            repo = github_client.get_repository(task.repo_name)

        workflow_runs = github_client.get_workflow_runs(repo)
    except Exception as e:
        app.logger.error(f"Failed to get workflow runs: {e}")
    
    return render_template('task_detail.html', 
                          task=task, 
                          student_repo_url=student_repo_url,
                          workflow_runs=workflow_runs,
                          is_teacher=current_user.is_teacher)


@app.route('/task/<int:task_id>/init_repo', methods=['POST'])
@login_required
def init_student_repo(task_id):
    """Создать персональный репозиторий студента под конкретное задание.

    Репозиторий создаётся в аккаунте студента (от имени студента, по его OAuth-токену).
    """

    if current_user.is_teacher:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('task_detail', task_id=task_id))

    task = Task.query.get_or_404(task_id)

    existing = Submission.query.filter_by(
        task_id=task.id,
        student_github_username=current_user.github_username,
    ).first()
    if existing and existing.student_repo_url:
        return redirect(url_for('task_detail', task_id=task_id))

    try:
        github_client = GitHubClient(current_user.access_token)

        # Форкаем базовый публичный репозиторий задания в аккаунт студента
        # task.repo_name хранит именно имя репозитория (без owner), repo_url хранит полный URL.
        org = app.config.get('GITHUB_ORG_NAME')
        base_full_name = f"{org}/{task.repo_name}" if org else task.repo_name
        repo = github_client.fork_repository(base_full_name)

        submission = existing or Submission(
            task_id=task.id,
            student_github_username=current_user.github_username,
        )
        submission.student_repo_url = repo.html_url
        db.session.add(submission)
        db.session.commit()

        flash('Ваш репозиторий для задания создан. Можно приступать к решению!', 'success')
        return redirect(url_for('task_detail', task_id=task_id))

    except Exception as e:
        flash(f'Ошибка создания репозитория: {str(e)}', 'error')
        return redirect(url_for('task_detail', task_id=task_id))

@app.route('/task/<int:task_id>/add_student', methods=['POST'])
@login_required
def add_student(task_id):
    if not current_user.is_teacher:
        return jsonify({'error': 'Access denied'}), 403
    
    task = Task.query.get_or_404(task_id)
    student_username = request.form.get('student_username')
    
    if not student_username:
        flash('Введите имя пользователя GitHub', 'error')
        return redirect(url_for('task_detail', task_id=task_id))
    
    # В fork-модели студентов не нужно добавлять в репозиторий задания.
    # Достаточно, чтобы студент сам сделал fork через кнопку "Создать мой репозиторий (fork)".
    flash('В текущем режиме (fork) студент сам создаёт репозиторий через кнопку на странице задания.', 'info')
    
    return redirect(url_for('task_detail', task_id=task_id))

@app.route('/task/<int:task_id>/refresh_results')
@login_required
def refresh_results(task_id):
    """Обновление результатов проверки из GitHub Actions"""
    task = Task.query.get_or_404(task_id)
    
    github_client = GitHubClient(app.config['GITHUB_ACCESS_TOKEN'])
    
    try:
        # В fork-модели результаты нужно подтягивать из репозиториев студентов.
        # Пробегаемся по всем submission, если известна ссылка на репозиторий.
        for submission in task.submissions:
            if not submission.student_repo_url:
                continue

            full_name = submission.student_repo_url.replace('https://github.com/', '').strip('/')
            try:
                repo = github_client.g.get_repo(full_name)
                runs = github_client.get_workflow_runs(repo)
                if runs:
                    last_run = runs[0]
                    submission.last_check_status = 'success' if last_run.conclusion == 'success' else 'failure'
                    submission.last_check_log = f"Run #{last_run.id}: {last_run.conclusion} - {last_run.html_url}"

                    # Пытаемся скачать score.json из artifacts и выставить оценку
                    try:
                        artifacts = last_run.get_artifacts()
                        for artifact in artifacts:
                            if artifact.name != 'autocheck-score':
                                continue

                            import io
                            import json as _json
                            import zipfile
                            import requests as _requests

                            r = _requests.get(artifact.archive_download_url, headers={
                                'Authorization': f'token {app.config["GITHUB_ACCESS_TOKEN"]}',
                                'Accept': 'application/vnd.github+json',
                            })
                            if r.status_code != 200:
                                continue

                            zf = zipfile.ZipFile(io.BytesIO(r.content))
                            # Ожидаем файл score.json внутри архива
                            for name in zf.namelist():
                                if name.endswith('score.json'):
                                    data = _json.loads(zf.read(name).decode('utf-8'))
                                    submission.score = int(data.get('score', 0))
                                    submission.max_score = 100
                                    db.session.commit()
                                    break
                            break
                    except Exception as e:
                        app.logger.error(f"Failed to load score artifact for {full_name}: {e}")

                    db.session.commit()
            except Exception as e:
                app.logger.error(f"Failed to refresh runs for {full_name}: {e}")
        
        flash('Результаты обновлены', 'success')
    except Exception as e:
        flash(f'Ошибка обновления: {str(e)}', 'error')
    
    return redirect(url_for('task_detail', task_id=task_id))

@app.route('/task/<int:task_id>/delete', methods=['POST'])
@login_required
def delete_task(task_id):
    if not current_user.is_teacher:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('tasks_list'))
    
    task = Task.query.get_or_404(task_id)
    
    if task.author_id != current_user.id:
        flash('Вы не можете удалить это задание', 'error')
        return redirect(url_for('tasks_list'))
    
    # Удаление репозитория (опционально)
    # github_client = GitHubClient(current_user.access_token)
    # try:
    #     repo = github_client.get_repository(task.repo_name)
    #     repo.delete()
    # except:
    #     pass
    
    db.session.delete(task)
    db.session.commit()
    
    flash(f'Задание "{task.title}" удалено', 'success')
    return redirect(url_for('tasks_list'))

if __name__ == '__main__':
    app.run(debug=True, port=5000)
