# -*- coding: utf-8 -*-
"""Конфигурация проекта (переменные окружения)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Подхватываем .env из корня проекта (ключ GigaChat и настройки лимитов)
try:
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass

SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'data.db'}")

STORAGE_DIR = Path(os.getenv("STORAGE_DIR", str(BASE_DIR / "storage")))

# --- LLM ---
GIGACHAT_AUTH_KEY = os.getenv("GIGACHAT_AUTH_KEY", "").strip()
GIGACHAT_MODEL = os.getenv("GIGACHAT_MODEL", "GigaChat-3-Ultra").strip()
GIGACHAT_SSL_VERIFY = os.getenv("GIGACHAT_SSL_VERIFY", "0") == "1"
LLM_MOCK = os.getenv("LLM_MOCK", "0") == "1"

# --- Лимиты ---
LLM_LIMIT_PER_MIN = int(os.getenv("LLM_LIMIT_PER_MIN", "6"))
LLM_LIMIT_PER_DAY = int(os.getenv("LLM_LIMIT_PER_DAY", "80"))
LLM_TOKEN_BUDGET_PER_DAY = int(os.getenv("LLM_TOKEN_BUDGET_PER_DAY", "150000"))

# --- Прочее ---
MAX_SOURCE_BYTES = 10 * 1024 * 1024          # 10 МБ
MAX_SOURCE_CHARS = 30_000                    # обрезка распарсенного текста
MAX_MESSAGE_CHARS = 2_000                    # длина сообщения ученика
TOKEN_TTL_DAYS = 30                          # срок жизни токен-ссылок
