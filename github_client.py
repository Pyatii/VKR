from github import Github
from github.GithubException import GithubException
from flask import current_app
import time


class GitHubClient:
    def __init__(self, access_token=None):
        self.access_token = access_token or current_app.config['GITHUB_ACCESS_TOKEN']
        if not self.access_token:
            raise ValueError("GitHub access token is required")
        self.g = Github(self.access_token)
    
    def get_user(self):
        """Получить текущего пользователя"""
        return self.g.get_user()
    
    def create_repository(self, repo_name, description="", private=True):
        """Создать репозиторий и вернуть его объект"""
        org_name = current_app.config.get('GITHUB_ORG_NAME')
        
        try:
            # --- 1. СОЗДАНИЕ РЕПОЗИТОРИЯ ---
            # Важно: если клиент инициализирован токеном пользователя (студента),
            # то по умолчанию создаём репозиторий в его личном аккаунте.
            if org_name and self.access_token == current_app.config.get('GITHUB_ACCESS_TOKEN'):
                org = self.g.get_organization(org_name)
                created = org.create_repo(
                    name=repo_name,
                    description=description,
                    private=private,
                    # Важно: auto_init=True создаёт README.md. Потом попытка создать README через API
                    # будет падать 422 (требуется sha для update). Нам удобнее стартовать с пустого репо.
                    auto_init=False,
                )
                full_name = created.full_name
                current_app.logger.info(f"Репозиторий создан в организации: {full_name}")
            else:
                user = self.get_user()
                created = user.create_repo(
                    name=repo_name,
                    description=description,
                    private=private,
                    auto_init=False,
                )
                full_name = created.full_name
                current_app.logger.info(f"Репозиторий создан в личном аккаунте: {full_name}")
            
            # Возвращаем созданный объект сразу. GitHub может ещё некоторое время отдавать 404 на операции
            # с контентом (propagation delay) — это обрабатывается ретраями в create_file().
            return created
            
        except GithubException as e:
            current_app.logger.error(f"Ошибка GitHub API: статус {e.status}, данные: {e.data}")
            raise

    def fork_repository(self, base_full_name: str, max_retries: int = 10):
        """Сделать fork репозитория в аккаунт текущего пользователя.

        base_full_name: "owner/repo" исходного репозитория.
        Возвращает объект репозитория форка.
        """

        try:
            base_repo = self.g.get_repo(base_full_name)
            forked = base_repo.create_fork()

            # Форк может создаваться асинхронно — ждём, пока начнёт находиться по full_name.
            for attempt in range(max_retries):
                try:
                    repo = self.g.get_repo(forked.full_name)
                    current_app.logger.info(f"✅ Форк готов: {repo.full_name}")
                    return repo
                except GithubException as e:
                    if e.status == 404 and attempt < max_retries - 1:
                        wait_time = 2 ** attempt
                        current_app.logger.warning(
                            f"Форк {forked.full_name} ещё не готов. Попытка {attempt + 1}/{max_retries}, ждём {wait_time}с..."
                        )
                        time.sleep(wait_time)
                        continue
                    raise

            raise Exception(f"Не удалось дождаться готовности форка {forked.full_name}")
        except GithubException as e:
            current_app.logger.error(f"Ошибка GitHub API при форке: статус {e.status}, данные: {e.data}")
            raise

    
    def create_file(self, repo, path, content, commit_message="Initial commit", max_retries=8):
        """Создать файл в репозитории.

        Важно: PyGithub сам кодирует content, передавать base64 НЕ нужно.
        404 после создания репозитория часто бывает из-за задержки распространения (repo/branch еще не готовы).
        """

        # Принимаем либо объект репозитория, либо full_name строкой
        if hasattr(repo, 'create_file'):
            repo_obj = repo
            full_name = getattr(repo, 'full_name', '<unknown>')
        else:
            full_name = str(repo)
            current_app.logger.warning(f"create_file получил строку вместо объекта: {full_name}")
            repo_obj = self.g.get_repo(full_name)

        for attempt in range(max_retries):
            try:
                repo_obj.create_file(
                    path=path,
                    message=commit_message,
                    content=content,
                )
                current_app.logger.info(f"✅ Файл '{path}' создан в {full_name}")
                return True
            except GithubException as e:
                if e.status == 404 and attempt < max_retries - 1:
                    # Экспоненциальная задержка: 1,2,4,8,...
                    wait_time = 2 ** attempt
                    current_app.logger.warning(
                        f"GitHub вернул 404 при создании '{path}' в {full_name}. "
                        f"Вероятно, репозиторий/ветка ещё не готовы. "
                        f"Попытка {attempt + 1}/{max_retries}, ждём {wait_time}с..."
                    )
                    time.sleep(wait_time)
                    continue
                if e.status == 409:
                    current_app.logger.info(f"ℹ Файл '{path}' уже существует в {full_name}")
                    return True

                # GitHub иногда возвращает 422 вместо 409, если файл уже существует
                # (и ожидает 'sha' для update). В этом случае обновляем файл.
                if e.status == 422 and isinstance(getattr(e, 'data', None), dict):
                    msg = str(e.data.get('message', ''))
                    if "sha" in msg and "wasn't supplied" in msg:
                        try:
                            existing = repo_obj.get_contents(path, ref=getattr(repo_obj, 'default_branch', None))
                            repo_obj.update_file(
                                path=path,
                                message=commit_message,
                                content=content,
                                sha=existing.sha,
                            )
                            current_app.logger.info(f"✅ Файл '{path}' обновлён в {full_name}")
                            return True
                        except Exception:
                            # Если update не удался — пробрасываем исходную ошибку ниже с логом
                            pass

                current_app.logger.error(
                    f"❌ Ошибка при создании файла '{path}' в {full_name}: статус {e.status}, данные: {getattr(e, 'data', None)}"
                )
                raise

        current_app.logger.error(f"❌ Не удалось создать файл '{path}' в {full_name} после {max_retries} попыток")
        return False
    
    def add_collaborator(self, repo, username, permission="push"):
        """Добавить студента как collaborator в репозиторий"""
        try:
            repo.add_to_collaborators(username, permission)
            return True
        except GithubException as e:
            current_app.logger.error(f"Failed to add collaborator {username}: {e}")
            return False
    
    def get_repository(self, repo_name):
        """Получить репозиторий по имени"""
        org_name = current_app.config.get('GITHUB_ORG_NAME')
        full_name = f"{org_name}/{repo_name}" if org_name else f"{self.get_user().login}/{repo_name}"
        return self.g.get_repo(full_name)
    
    def get_workflow_runs(self, repo):
        """Получить последние запуски workflow"""
        try:
            workflows = repo.get_workflows()
            for workflow in workflows:
                # У нас есть несколько возможных имён (например, "AutoCheck" и "AutoCheck - Style Check").
                # Поэтому фильтруем по префиксу.
                if workflow.name and workflow.name.startswith("AutoCheck"):
                    runs = workflow.get_runs()
                    return list(runs)[:10]  # Последние 10 запусков
            return []
        except GithubException as e:
            current_app.logger.error(f"Failed to get workflows: {e}")
            return []
