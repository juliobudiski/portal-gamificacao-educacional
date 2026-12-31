"""
Módulo de Configuração (Config)

Define as variáveis de ambiente, configurações do banco de dados (SQLAlchemy),
chaves secretas (JWT, Flask) e diretórios do sistema.
"""
import os
import logging
from dotenv import load_dotenv
from datetime import timedelta
load_dotenv()

class Config:
    _db_uri = os.getenv('DATABASE_URL', 'sqlite:///app.db')
    SQLALCHEMY_DATABASE_URI = _db_uri
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # Otimização de concorrência para bancos que suportam pooling (PostgreSQL/MySQL).
    # SQLite usa StaticPool ou NullPool e não aceita pool_size/max_overflow/pool_timeout.
    if _db_uri.startswith('sqlite'):
        SQLALCHEMY_ENGINE_OPTIONS = {}
    else:
        SQLALCHEMY_ENGINE_OPTIONS = {
            'pool_size': int(os.getenv('DB_POOL_SIZE', 20)),
            'max_overflow': int(os.getenv('DB_MAX_OVERFLOW', 20)),
            'pool_timeout': 30,
            'pool_recycle': 1800
        }
    
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-portal-gamificacao')
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY', 'dev-jwt-secret-portal-gamificacao')
    try:
        _jwt_hours = max(1, min(24, int(os.getenv('JWT_ACCESS_TOKEN_HOURS', '4'))))
    except (TypeError, ValueError):
        _jwt_hours = 4
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=_jwt_hours)
    UPLOAD_FOLDER = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'uploads/avatars')
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
    
    # Integrações de terceiros (Soft Fail com fallback amigável)
    GOOGLE_CLIENT_ID_BACKEND = os.getenv('GOOGLE_CLIENT_ID_BACKEND', None)
    
    if not GOOGLE_CLIENT_ID_BACKEND:
        logging.warning("⚠️ [Config Soft-Fail] GOOGLE_CLIENT_ID_BACKEND ausente no .env. Login via Google desabilitado para este ambiente.")
