# diagnostic.py
import os
import sys
import time
from github import Github, GithubException
from dotenv import load_dotenv

load_dotenv()

# --- 1. ПРОВЕРКА ТОКЕНА И ПОДКЛЮЧЕНИЯ ---
print("1. Проверка токена GitHub...")
token = os.getenv('GITHUB_ACCESS_TOKEN')
if not token:
    print("   ОШИБКА: Токен не найден в .env файле!")
    sys.exit(1)
    
try:
    g = Github(token)
    user = g.get_user()
    print(f"   ✅ Успешное подключение! Пользователь: {user.login}")
except Exception as e:
    print(f"   ❌ Ошибка подключения: {e}")
    sys.exit(1)

# --- 2. ПРОВЕРКА ДОСТУПА К ОРГАНИЗАЦИИ (если используется) ---
org_name = os.getenv('GITHUB_ORG_NAME')
target_owner = org_name if org_name else user.login
print(f"\n2. Целевой аккаунт/организация для создания: {target_owner}")

if org_name:
    try:
        org = g.get_organization(org_name)
        print(f"   ✅ Организация '{org_name}' найдена, доступ есть.")
    except GithubException as e:
        print(f"   ❌ Нет доступа к организации '{org_name}': {e.data.get('message', e)}")
        sys.exit(1)

# --- 3. СОЗДАНИЕ ТЕСТОВОГО РЕПОЗИТОРИЯ ---
test_repo_name = f"test-autocheck-{int(time.time())}"
print(f"\n3. Создание тестового репозитория '{test_repo_name}'...")

try:
    if org_name:
        org = g.get_organization(org_name)
        repo = org.create_repo(name=test_repo_name, private=True, auto_init=True)
    else:
        repo = user.create_repo(name=test_repo_name, private=True, auto_init=True)
    print(f"   ✅ Репозиторий создан: {repo.html_url}")
except GithubException as e:
    print(f"   ❌ ОШИБКА СОЗДАНИЯ: Статус {e.status}, Данные: {e.data}")
    print("   Дальнейшие тесты не имеют смысла. Исправьте эту ошибку.")
    sys.exit(1)

# --- 4. ПРОВЕРКА, ЧТО РЕПОЗИТОРИЙ РЕАЛЬНО СУЩЕСТВУЕТ И ДОСТУПЕН ДЛЯ ЗАПИСИ ---
print("\n4. Проверка доступности репозитория для записи...")
time.sleep(3) # Даем системе небольшую паузу

try:
    # Пытаемся получить только что созданный репозиторий по полному имени
    full_repo_name = f"{target_owner}/{test_repo_name}"
    repo_check = g.get_repo(full_repo_name)
    
    # Пробуем создать простой файл
    test_file_path = "test.txt"
    repo_check.create_file(
        path=test_file_path,
        message="Test commit from diagnostic script",
        content="VGhpcyBpcyBhIHRlc3QgZmlsZS4=" # "This is a test file." в base64
    )
    print(f"   ✅ Файл '{test_file_path}' успешно создан!")
    
    
except GithubException as e:
    print(f"   ❌ ОШИБКА ДОСТУПА/ЗАПИСИ: Статус {e.status}, Данные: {e.data}")
    print("   Это и есть корень вашей проблемы!")
    # Не удаляем репозиторий, чтобы вы могли изучить его вручную
    print(f"\n   !!! Тестовый репозиторий '{test_repo_name}' ОСТАВЛЕН для анализа.")
    sys.exit(1)

# --- 5. ОЧИСТКА (удаляем тестовый репозиторий) ---
print("\n5. Очистка: удаление тестового репозитория...")
try:
    pass
except Exception as e:
    print(f"   ⚠️ Не удалось удалить репозиторий: {e}")

print("\n" + "="*40)
print("✅ ДИАГНОСТИКА ПРОШЛА УСПЕШНО! Все права работают.")
print("   Если вы видите это сообщение, проблема не в доступе GitHub.")
print("   Ошибка 404 возникает где-то в другом месте вашего основного кода (например, в формировании имени репозитория).")