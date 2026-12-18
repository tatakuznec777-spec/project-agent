# -*- coding: utf-8 -*-
"""Подключение к БД: engine, сессии, базовый класс."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app import config

connect_args = {}
if config.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(config.DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    from app import models  # noqa: F401  (регистрация моделей)
    config.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    # миграция: колонка structure (шаблон разделов учителя) появилась позже таблицы
    from sqlalchemy import text

    with engine.connect() as conn:
        cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(projects)")]
        if "structure" not in cols:
            conn.exec_driver_sql(
                "ALTER TABLE projects ADD COLUMN structure TEXT NOT NULL DEFAULT ''"
            )
            conn.commit()
