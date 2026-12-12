# -*- coding: utf-8 -*-
"""Лимиты LLM на пользователя: в минуту, в день, дневной бюджет токенов."""
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import config
from app.models import Usage


def _window_start() -> datetime:
    return datetime.utcnow() - timedelta(minutes=1)


def _day_start() -> datetime:
    return datetime.utcnow() - timedelta(days=1)


def check_limits(db: Session, user_key: str) -> None:
    """Бросает HTTPException 429, если лимиты исчерпаны."""
    minute_count = (
        db.query(func.count(Usage.id))
        .filter(Usage.user_key == user_key, Usage.created_at >= _window_start())
        .scalar()
        or 0
    )
    if minute_count >= config.LLM_LIMIT_PER_MIN:
        raise HTTPException(
            status_code=429,
            detail="Лимит запросов: не более "
            f"{config.LLM_LIMIT_PER_MIN} в минуту. Подожди немного и попробуй снова.",
        )

    day_rows = db.query(Usage).filter(Usage.user_key == user_key, Usage.created_at >= _day_start()).all()
    day_count = len(day_rows)
    day_tokens = sum(r.tokens for r in day_rows)
    if day_count >= config.LLM_LIMIT_PER_DAY:
        raise HTTPException(
            status_code=429,
            detail=f"Дневной лимит запросов исчерпан ({config.LLM_LIMIT_PER_DAY}). "
            "Продолжи завтра — а пока можешь поработать над текстом в редакторе.",
        )
    if day_tokens >= config.LLM_TOKEN_BUDGET_PER_DAY:
        raise HTTPException(
            status_code=429,
            detail="Исчерпан дневной бюджет токенов. Попробуй завтра или обратись к учителю.",
        )


def record_usage(db: Session, user_key: str, tokens: int, endpoint: str = "chat") -> None:
    db.add(Usage(user_key=user_key, endpoint=endpoint, tokens=max(0, int(tokens))))
    db.commit()


def quotas(db: Session, user_key: str) -> dict:
    """Текущий остаток квот — для ответов API и UI."""
    minute_count = (
        db.query(func.count(Usage.id))
        .filter(Usage.user_key == user_key, Usage.created_at >= _window_start())
        .scalar()
        or 0
    )
    day_rows = db.query(Usage).filter(Usage.user_key == user_key, Usage.created_at >= _day_start()).all()
    day_tokens = sum(r.tokens for r in day_rows)
    return {
        "per_min_left": max(0, config.LLM_LIMIT_PER_MIN - minute_count),
        "per_day_left": max(0, config.LLM_LIMIT_PER_DAY - len(day_rows)),
        "tokens_day_left": max(0, config.LLM_TOKEN_BUDGET_PER_DAY - day_tokens),
    }
