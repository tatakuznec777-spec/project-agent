# -*- coding: utf-8 -*-
"""Этапы проекта — чеклист, общий для всех проектов MVP."""

STAGES = [
    {
        "key": "goal",
        "num": 1,
        "title": "Цель и вопрос исследования",
        "hint": "Сформулируй, что хочешь выяснить и зачем.",
    },
    {
        "key": "plan",
        "num": 2,
        "title": "План и методы",
        "hint": "Разбери работу на этапы, выбери способы сбора информации.",
    },
    {
        "key": "sources",
        "num": 3,
        "title": "Источники и материалы",
        "hint": "Найди и загрузи источники, из которых будешь работать.",
    },
    {
        "key": "draft",
        "num": 4,
        "title": "Черновик работы",
        "hint": "Напиши черновик в редакторе — по частям, не всё сразу.",
    },
    {
        "key": "check",
        "num": 5,
        "title": "Проверка логики",
        "hint": "Попроси агента проверить логику и завершённость, исправь замечания.",
    },
    {
        "key": "format",
        "num": 6,
        "title": "Оформление и список литературы",
        "hint": "Оформи работу по требованиям и собери список литературы.",
    },
    {
        "key": "defense",
        "num": 7,
        "title": "Защита",
        "hint": "Подготовь краткий рассказ о проекте: цель, методы, выводы.",
    },
]

STAGE_KEYS = [s["key"] for s in STAGES]
STAGE_TITLES = {s["key"]: s["title"] for s in STAGES}


def stages_with_status(progress: dict[str, str]) -> list[dict]:
    """Чеклист с статусами ученика (progress: stage_key -> status)."""
    out = []
    for s in STAGES:
        item = dict(s)
        item["status"] = progress.get(s["key"], "not_started")
        out.append(item)
    return out
