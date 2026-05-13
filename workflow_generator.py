import yaml
from typing import Dict, List, Any
import json

class WorkflowGenerator:
    @staticmethod
    def generate_io_workflow(language: str, version: str, test_cases: List[Dict]) -> str:
        """Генерация workflow для тестирования ввода-вывода"""
        
        # Определяем команду запуска в зависимости от языка
        run_commands = {
            'python': 'python solution.py',
            'javascript': 'node solution.js',
            'java': 'javac Solution.java && java Solution',
            'cpp': 'g++ solution.cpp -o solution && ./solution',
            'c': 'gcc solution.c -o solution && ./solution'
        }
        
        run_command = run_commands.get(language, 'python solution.py')
        
        tests_json = json.dumps(test_cases, ensure_ascii=False)

        # Важно: runner_py НЕ должен быть f-string'ом Python на нашей стороне,
        # иначе конструкции вида print(f"...{i}...") будут пытаться подставиться
        # при генерации workflow и упадут с NameError.
        runner_py_template = '''
import json
import subprocess
import sys

TESTS = json.loads(r"""__TESTS_JSON__""")
RUN_COMMAND = r"""__RUN_COMMAND__"""

passed = 0
total = len(TESTS)

def norm(s: str) -> str:
    # Normalize newlines
    return (s or "").replace("\\r\\n", "\\n").rstrip("\\n")

for i, t in enumerate(TESTS, start=1):
    inp = t.get("input", "")
    exp = t.get("expected_output", "")

    print(f"Running test {i}/{total}...")
    p = subprocess.run(
        RUN_COMMAND,
        input=(inp or ""),
        text=True,
        capture_output=True,
        shell=True,
    )

    out = norm(p.stdout)
    exp2 = norm(exp)
    if p.returncode == 0 and out == exp2:
        passed += 1
        print("PASS")
    else:
        print("FAIL")
        if p.stderr:
            print("stderr:", p.stderr)
        print(f"Expected: [{exp2}]")
        print(f"Got:      [{out}]")

score = int(round(100 * passed / total)) if total else 0
data = {"passed": passed, "total": total, "score": score}
with open("score.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False)
print("SCORE_JSON:", data)

sys.exit(0 if passed == total else 1)
'''.strip()

        runner_py = (
            runner_py_template
            .replace('__TESTS_JSON__', tests_json)
            .replace('__RUN_COMMAND__', run_command)
        )

        test_steps = [
            {
                'name': 'Create test runner',
                'run': f'cat > autocheck_runner.py << "EOF"\n{runner_py}\nEOF'
            },
            {
                'name': 'Run tests',
                'run': 'python autocheck_runner.py'
            },
            {
                'name': 'Upload score artifact',
                'if': 'always()',
                'uses': 'actions/upload-artifact@v4',
                'with': {'name': 'autocheck-score', 'path': 'score.json'}
            },
        ]
        
        workflow = {
            'name': 'AutoCheck',
            'on': ['push', 'pull_request'],
            'jobs': {
                'test': {
                    'runs-on': 'ubuntu-latest',
                    'steps': [
                        {'name': 'Checkout code', 'uses': 'actions/checkout@v4'},
                        WorkflowGenerator._get_setup_step(language, version),
                        *test_steps,
                        {'name': 'All tests passed', 'run': 'echo "All tests passed successfully!"'}
                    ]
                }
            }
        }
        
        return yaml.dump(workflow, allow_unicode=True, sort_keys=False)
    
    @staticmethod
    def generate_function_workflow(language: str, version: str, function_name: str, test_cases: List[Dict]) -> str:
        """Генерация workflow для тестирования функций"""
        
        if language == 'python':
            test_script = WorkflowGenerator._generate_python_function_tests(function_name, test_cases)
        elif language == 'javascript':
            test_script = WorkflowGenerator._generate_javascript_function_tests(function_name, test_cases)
        else:
            test_script = WorkflowGenerator._generate_python_function_tests(function_name, test_cases)
        
        workflow = {
            'name': 'AutoCheck',
            'on': ['push', 'pull_request'],
            'jobs': {
                'test': {
                    'runs-on': 'ubuntu-latest',
                    'steps': [
                        {'name': 'Checkout code', 'uses': 'actions/checkout@v4'},
                        WorkflowGenerator._get_setup_step(language, version),
                        {
                            'name': 'Create test file',
                            'run': f'cat > test_runner.py << "EOF"\n{test_script}\nEOF'
                        },
                        {
                            'name': 'Run tests',
                            'run': f'{WorkflowGenerator._get_test_command(language)} test_runner.py'
                        },
                        {
                            'name': 'Upload score artifact',
                            'if': 'always()',
                            'uses': 'actions/upload-artifact@v4',
                            'with': {
                                'name': 'autocheck-score',
                                'path': 'score.json'
                            }
                        }
                    ]
                }
            }
        }
        
        return yaml.dump(workflow, allow_unicode=True, sort_keys=False)
    
    @staticmethod
    def generate_style_workflow(language: str, lint_rules: List[str]) -> str:
        """Генерация workflow для проверки стиля кода"""
        
        lint_config = {
            'python': {
                'tool': 'flake8',
                'install': 'pip install flake8',
                'command': 'flake8 . --max-line-length=120',
                'rules': lint_rules
            },
            'javascript': {
                'tool': 'eslint',
                'install': 'npm install -g eslint',
                'command': 'eslint .',
                'rules': lint_rules
            }
        }
        
        config = lint_config.get(language, lint_config['python'])
        
        workflow = {
            'name': 'AutoCheck - Style Check',
            'on': ['push', 'pull_request'],
            'jobs': {
                'lint': {
                    'runs-on': 'ubuntu-latest',
                    'steps': [
                        {'name': 'Checkout code', 'uses': 'actions/checkout@v4'},
                        {'name': 'Setup environment', 'run': config['install']},
                        {'name': 'Check code style', 'run': config['command']}
                    ]
                }
            }
        }
        
        return yaml.dump(workflow, allow_unicode=True, sort_keys=False)
    
    @staticmethod
    def _get_setup_step(language: str, version: str) -> Dict:
        """Получить шаг установки языка"""
        setups = {
            'python': {
                'name': 'Setup Python',
                'uses': 'actions/setup-python@v4',
                'with': {'python-version': version}
            },
            'javascript': {
                'name': 'Setup Node.js',
                'uses': 'actions/setup-node@v4',
                'with': {'node-version': version}
            },
            'java': {
                'name': 'Setup Java',
                'uses': 'actions/setup-java@v3',
                'with': {'distribution': 'temurin', 'java-version': version}
            }
        }
        return setups.get(language, setups['python'])
    
    @staticmethod
    def _get_test_command(language: str) -> str:
        commands = {
            'python': 'python',
            'javascript': 'node',
            'java': 'java',
            'cpp': './solution'
        }
        return commands.get(language, 'python')
    
    @staticmethod
    def _generate_python_function_tests(function_name: str, test_cases: List[Dict]) -> str:
        """Генерация Python-скрипта с юнит-тестами"""
        tests = []
        for i, test in enumerate(test_cases):
            tests.append(f"""
    def test_case_{i}(self):
        result = {function_name}({test['args']})
        expected = {test['expected']}
        self.assertEqual(result, expected, f"Test {i}: expected {{expected}}, got {{result}}")
""")
        
        return f'''
import unittest
import json
from solution import {function_name}

class TestSolution(unittest.TestCase):
{''.join(tests)}

class CountingResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._total = 0
        self._failed = 0

    def startTest(self, test):
        self._total += 1
        return super().startTest(test)

    def addFailure(self, test, err):
        self._failed += 1
        return super().addFailure(test, err)

    def addError(self, test, err):
        self._failed += 1
        return super().addError(test, err)

if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestSolution)
    runner = unittest.TextTestRunner(verbosity=2, resultclass=CountingResult)
    result = runner.run(suite)

    total = getattr(result, '_total', result.testsRun)
    failed = getattr(result, '_failed', len(result.failures) + len(result.errors))
    passed = max(total - failed, 0)
    score = int(round(100 * passed / total)) if total else 0

    with open('score.json', 'w', encoding='utf-8') as f:
        json.dump({'passed': passed, 'total': total, 'score': score}, f, ensure_ascii=False)

    raise SystemExit(0 if result.wasSuccessful() else 1)
'''
    
    @staticmethod
    def _generate_javascript_function_tests(function_name: str, test_cases: List[Dict]) -> str:
        """Генерация JavaScript-скрипта с тестами"""
        # Передаём тесты как JSON, чтобы можно было посчитать баллы и сохранить score.json
        tests_json = json.dumps([
            {'args': test.get('args', ''), 'expected': test.get('expected', '')}
            for test in test_cases
        ], ensure_ascii=False)

        # Важно: ожидаем, что студент экспортирует функцию по имени function_name
        return f'''
const fs = require('fs');
const solution = require('./solution.js');

const fn = solution['{function_name}'];
const tests = JSON.parse({json.dumps(tests_json)});

let passed = 0;
const total = tests.length;

if (typeof fn !== 'function') {{
  // score.json всё равно создаём, чтобы преподаватель видел 0/total
  fs.writeFileSync('score.json', JSON.stringify({{passed: 0, total, score: 0}}));
  console.error('Function {function_name} not found in solution.js');
  process.exit(1);
}}

for (let i = 0; i < total; i++) {{
  const t = tests[i];
  let ok = false;
  try {{
    const args = eval(`[${{t.args}}]`);
    const expected = eval(`${{t.expected}}`);
    const result = fn(...args);
    ok = (result === expected);
  }} catch (e) {{
    ok = false;
  }}

  if (ok) passed++;
  console.log(`Test ${{i + 1}}/${{total}}: ${{ok ? 'PASS' : 'FAIL'}}`);
}}

const score = total ? Math.round(100 * passed / total) : 0;
fs.writeFileSync('score.json', JSON.stringify({{passed, total, score}}));

process.exit(passed === total ? 0 : 1);
'''
    
    @staticmethod
    def generate_readme(task_title: str, description: str, language: str) -> str:
        """Генерация README для репозитория студента"""
        return f"""# {task_title}

## Описание задания
{description}

## Язык программирования
{language}

## Инструкция
1. Склонируйте репозиторий
2. Создайте файл с решением (`solution.py` или соответствующий вашему языку)
3. Запустите проверку через `git push`
4. Результаты проверки появятся во вкладке Actions

## Проверка
После каждого push автоматически запускаются тесты. Результаты можно увидеть в GitHub Actions.
"""
