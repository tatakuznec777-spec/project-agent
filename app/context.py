# -*- coding: utf-8 -*-
"""Сборка контекста сессии для системного промпта LLM."""
from sqlalchemy.orm import Session

from app.models import Draft, Project, Source, StageProgress, Student
from app.stages import STAGE_TITLES


def build_context(db: Session, student: Student, project: Project, stage_key: str) -> str:
    """Контекст: проект, этап, прогресс, источники, черновик — как ДАННЫЕ для промпта."""
    lines: list[str] = []
    lines.append(f"Проект: «{project.title}»")
    if project.description:
        lines.append(f"Описание проекта: {project.description[:500]}")
    if project.requirements:
        lines.append(f"Требования к работе: {project.requirements[:500]}")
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
