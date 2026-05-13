# find_the_repo.py
import os
from github import Github
from dotenv import load_dotenv

load_dotenv()

token = os.getenv('GITHUB_ACCESS_TOKEN')
org_name = os.getenv('GITHUB_ORG_NAME')

print(f"Переменная GITHUB_ORG_NAME = '{org_name}'")

g = Github(token)
user = g.get_user()
print(f"Токен принадлежит пользователю: {user.login}")

# Пробуем получить пользователя/организацию, где может быть репозиторий
print("\n1. Проверяем личные репозитории пользователя:")
try:
    for repo in user.get_repos():
        print(f"   - {repo.full_name}")
except Exception as e:
    print(f"   Ошибка: {e}")

if org_name:
    print(f"\n2. Проверяем репозитории организации '{org_name}':")
    try:
        org = g.get_organization(org_name)
        for repo in org.get_repos():
            print(f"   - {repo.full_name}")
    except Exception as e:
        print(f"   Ошибка: {e}")
else:
    print("\n2. Организация не указана в .env")

print("\n3. Создаем тестовый репозиторий 'test-location-repo':")
test_repo_name = "test-location-repo"
try:
    if org_name:
        org = g.get_organization(org_name)
        org.create_repo(test_repo_name, private=True, auto_init=True)
        print(f"   Репозиторий создан в организации {org_name}")
    else:
        user.create_repo(test_repo_name, private=True, auto_init=True)
        print(f"   Репозиторий создан в личном аккаунте {user.login}")
    
    # Проверяем, где он появился
    print("\n4. Ищем созданный репозиторий:")
    found = False
    
    # Ищем в личных
    for repo in user.get_repos():
        if repo.name == test_repo_name:
            print(f"   НАЙДЕН в личных репозиториях: {repo.full_name}")
            found = True
            repo.delete()
            print(f"   Тестовый репозиторий удален.")
            break
    
    # Если не нашли в личных, ищем в организации
    if not found and org_name:
        org = g.get_organization(org_name)
        for repo in org.get_repos():
            if repo.name == test_repo_name:
                print(f"   НАЙДЕН в организации: {repo.full_name}")
                found = True
                repo.delete()
                print(f"   Тестовый репозиторий удален.")
                break
    
    if not found:
        print("   НЕ НАЙДЕН! Это и есть проблема.")
        
except Exception as e:
    print(f"   Ошибка: {e}")