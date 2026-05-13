import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-secret-key-change-in-production'
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or 'sqlite:///autocheck.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # GitHub OAuth
    GITHUB_CLIENT_ID = os.environ.get('GITHUB_CLIENT_ID')
    GITHUB_CLIENT_SECRET = os.environ.get('GITHUB_CLIENT_SECRET')
    
    # GitHub для создания репозиториев
    GITHUB_ACCESS_TOKEN = os.environ.get('GITHUB_ACCESS_TOKEN')  # Personal Access Token преподавателя
    GITHUB_ORG_NAME = os.environ.get('GITHUB_ORG_NAME')  # Организация для репозиториев студентов (опционально)