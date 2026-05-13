from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime
import json

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    github_id = db.Column(db.String(100), unique=True, nullable=False)
    github_username = db.Column(db.String(100), nullable=False)
    avatar_url = db.Column(db.String(500))
    access_token = db.Column(db.String(500))  # Токен пользователя для действий от его имени
    is_teacher = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    tasks = db.relationship('Task', backref='author', lazy=True)

class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    language = db.Column(db.String(50), default='python')
    language_version = db.Column(db.String(20), default='3.11')
    test_type = db.Column(db.String(50), default='io')  # 'io', 'function', 'style'
    test_config = db.Column(db.Text, default='{}')  # JSON с настройками тестов
    repo_name = db.Column(db.String(200))  # Имя созданного репозитория
    repo_url = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    
    submissions = db.relationship('Submission', backref='task', lazy=True)
    
    def get_test_config(self):
        return json.loads(self.test_config)
    
    def set_test_config(self, config):
        self.test_config = json.dumps(config)

class Submission(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_github_username = db.Column(db.String(100), nullable=False)
    student_repo_url = db.Column(db.String(500))
    last_check_status = db.Column(db.String(50), default='pending')  # pending, success, failure
    last_check_log = db.Column(db.Text)
    score = db.Column(db.Integer, default=0)
    max_score = db.Column(db.Integer, default=100)
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'))