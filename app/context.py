# -*- coding: utf-8 -*-
"""Сборка контекста сессии для системного промпта LLM."""
from sqlalchemy.orm import Session

from app.models import Draft, Project, Source, StageProgress, Student
from app.stages import STAGE_TITLES


# Мостик «этап → разделы»: какими разделами черновика занимаемся на этапе.
# Имена должны совпадать с разделами из структуры учителя — несовпавшие просто не предложим.
STAGE_SECTIONS: dict[str, list[str]] = {
    "goal": ["Актуальность", "Проблема", "Гипотеза", "Цель"],
    "plan": ["Задачи", "Методы", "Ожидаемые результаты"],
    "sources": [],
    "draft": ["Основная часть", "Глава 1", "Вывод к главе 1", "Глава 2", "Вывод к главе 2"],
    "check": ["Заключение"],
    "format": [],
    "defense": [],
}


def build_context(db: Session, student: Student, project: Project, stage_key: str) -> str:
    """Контекст: проект, этап, прогресс, источники, черновик — как ДАННЫЕ для промпта."""
    lines: list[str] = []
    lines.append(f"Проект: «{project.title}»")
    if project.description:
        lines.append(f"Описание проекта: {project.description[:500]}")
    if project.requirements:
        lines.append(f"Требования к работе: {project.requirements[:500]}")
    if project.structure:
        secs = " / ".join(s.strip() for s in project.structure.splitlines() if s.strip())
        lines.append(
            f"Разделы шаблона работы (ученик заполняет их в черновике): {secs[:400]}"
        )
        have = {s.strip().casefold() for s in project.structure.splitlines() if s.strip()}
        matched = [s for s in STAGE_SECTIONS.get(stage_key, []) if s.casefold() in have]
        if matched:
            lines.append(
                "На этом этапе с учеником работаем над разделами: "
                + ", ".join(matched)
                + " — направляй его к заполнению этих разделов черновика "
                "(поля в «Черновике» названы так же)."
            )
    if project.deadline:
        lines.append(f"Срок сдачи: {project.deadline.isoformat()}")

    lines.append(f"Текущий этап: {STAGE_TITLES.get(stage_key, stage_key)}")

    rows = db.query(StageProgress).filter(StageProgress.student_id == student.id).all()
    progress = {r.stage_key: r.status for r in rows}
    done = [STAGE_TITLES.get(k, k) for k, v in progress.items() if v == "done"]
    if done:
        lines.append("Завершённые этапы: " + "; ".join(done))

    sources = (
        db.query(Source)
        .filter(Source.student_id == student.id)
        .order_by(Source.created_at.desc())
        .limit(3)
        .all()
    )
    if sources:
        lines.append("Загруженные источники (единственный разрешённый источник фактов и цитат):")
        for s in sources:
            excerpt = (s.parsed_text or "")[:1500]
            lines.append(f"— «{s.filename}»:\n{excerpt}")
    else:
        lines.append("Источники ещё не загружены: не выдумывай факты и цитаты, подскажи, как искать.")

    draft = db.query(Draft).filter(Draft.student_id == student.id).first()
    if draft and draft.content.strip():
        lines.append("Черновик ученика (для проверки по запросу, НЕ переписывать):\n" + draft.content[:3000])

    return "\n".join(lines)
