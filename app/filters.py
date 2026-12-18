# -*- coding: utf-8 -*-
"""Фильтры фасилитации: готовые цели/анкеты в ответах модели.

Модуль без зависимостей от FastAPI — его импортируют и сервер, и тестовые скрипты.
"""
import re

# --- Страховка фасилитации: ловим готовые формулировки цели в ответе модели ---
# --- Страховка фасилитации v3: ловим ГОТОВУЮ цель в любых обёртках ---
_GOAL_VERBS = (
    "изучить|исследовать|выявить|установить|определить|проанализировать|"
    "понять|сформулировать|раскрыть|доказать|сравнить|выяснить|провести"
)
_GOAL_HEAD = re.compile(
    r"(?im)^[#>*\s]*(?:цель|гипотеза|исследовательский\s+вопрос)(?:\s+проекта|моего\s+исследования)?\s*[:：]"
)
_GOAL_LINE = re.compile(rf"(?im)^[#>*\s«\"'“\-\–—]*(?:{_GOAL_VERBS})\b")
_GOAL_PHRASE = re.compile(
    r"(?i)(?:цель\s+(?:моего\s+)?исследования\s*[–—-]|"
    r"предлага[юеи]\s+такой\s+вариант|улучшенный\s+вариант\s+твоей\s+цели|"
    r"вариант\s+твоей\s+цели|другой\s+вариант\s*[:：]|"
    r"можно\s+сформулировать\s+так|попробуй\s+сформулировать\s+цель|"
    r"сформулируем\s+цель|цель\s+должна\s+быть\s*:|напиши\s+цель\s+примерно\s+так|"
    r"вот\s+вариант(?:ы)?\s+цели|предлагаю\s+такую\s+цель)"
)
_GOAL_STOP = set(
    "и в на с для у о что как при за от но а же бы ли не его её их мы ты я вы к по из до это "
    "также очень между через вокруг под над".split()
)


def _norm_words(text: str) -> list:
    return [
        w
        for w in re.findall(r"[\wа-яёА-ЯЁ0-9]+", text.lower())
        if w not in _GOAL_STOP
    ]


def _is_echo(line: str, user_text: str) -> bool:
    """Строка повторяет то, что ученик написал сам, — эхо его слов, а не готовая цель."""
    lw = _norm_words(line)
    uw = set(_norm_words(user_text))
    if not lw or not uw:
        return False
    hit = sum(1 for w in lw if w in uw)
    return hit / len(lw) >= 0.75


def _ready_goal(text: str, user_text: str = "") -> bool:
    """Эвристика: ответ содержит готовую цель/гипотезу — нарушение принципа фасилитатора."""
    if _GOAL_PHRASE.search(text):
        return True
    for line in text.splitlines():
        if (_GOAL_HEAD.match(line) or _GOAL_LINE.match(line)) and not _is_echo(
            line, user_text
        ):
            return True
    return False


# Готовые материалы для копирования: анкеты, списки вопросов, шаблоны
_MATERIAL_HEADER = re.compile(r"(?im)^#{1,6}\s*анкета|^анкета\s+для\s+исследования\b")
_MATERIAL_PHRASE = re.compile(
    r"(?i)(вот\s+(?:готовый\s+)?черновик\s+анкеты|улучшенный\s+вариант\s+вопросов|"
    r"пример\s+структуры\s+анкеты|вот\s+план[^.\n]{0,40}анкетирован|"
    r"вот\s+(?:готовый\s+)?план\s+действий)"
)


def _ready_material(text: str) -> bool:
    """Эвристика: ответ — готовая анкета/список вопросов/шаблон для копирования."""
    if _MATERIAL_HEADER.search(text) or _MATERIAL_PHRASE.search(text):
        return True
    if text.count("🟢") >= 3:  # варианты ответов в готовой анкете
        return True
    return False


def _bad_reply(text: str, user_text: str = "") -> set:
    kinds = set()
    if _ready_goal(text, user_text):
        kinds.add("goal")
    if _ready_material(text):
        kinds.add("material")
    return kinds
