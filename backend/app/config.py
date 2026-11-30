"""Настройки приложения. Значения берутся из переменных окружения."""
import os
import secrets

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://ctflow:ctflow@localhost:5432/ctflow")
SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)  # Без заданного ключа токены действуют до перезапуска сервера.
TOKEN_TTL_MINUTES = int(os.getenv("TOKEN_TTL_MINUTES", "480"))
FRONTEND_DIR = os.getenv("FRONTEND_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
