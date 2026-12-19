# -*- coding: utf-8 -*-
"""FastAPI-приложение «Агент сопровождения проектной работы» — ядро MVP.

Маршруты:
- /api/auth/*    — регистрация и вход учителя
- /api/projects  — CRUD проектов (учитель)
- /api/join      — вход ученика по токен-ссылке (без регистрации)
- /api/student/* — чеклист, чат с агентом, источники, черновик, квоты
- /api/health    — статус сервиса (режим LLM, версия)
"""
import random
import re
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, File, Header, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import config, context, limits, llm, parsing, security
from app.database import get_db, init_db
from app.schemas import (
    ChatIn,
    ChatOut,
    DraftIn,
    DraftOut,
    JoinIn,
    JoinOut,
    LoginIn,
    ProjectCreate,
    ProjectOut,
    RegisterIn,
    StageStatusIn,
    StudentOut,
    SummaryIn,
    TokenOut,
)
from app.models import Draft, Message, Project, Remark, Source, StageProgress, Student, Summary, Teacher, TeacherSession, Usage
from app.stages import STAGE_KEYS, stages_with_status

app = FastAPI(title="ПроГи — агент сопровождения проектной работы", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup():
    init_db()


# ---------------------------------------------------------------------------
# Зависимости: текущий учитель / текущий ученик
# ---------------------------------------------------------------------------
def get_current_teacher(
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
) -> Teacher:
    token = security.bearer(authorization)
    if not token:
        raise HTTPException(401, "Требуется вход учителя")
    row = db.get(TeacherSession, token)
    if not row:
        raise HTTPException(401, "Сессия не найдена или истекла")
    teacher = db.get(Teacher, row.teacher_id)
    if not teacher:
        raise HTTPException(401, "Пользователь не найден")
    return teacher


def get_current_student(
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
) -> Student:
    token = security.bearer(authorization)
    if not token:
        raise HTTPException(401, "Требуется вход ученика")
    student = db.query(Student).filter(Student.token == token).first()
    if not student:
        raise HTTPException(401, "Неверная ссылка-вход или она отозвана")
    # фиксируем активность
    student.last_active = datetime.utcnow()
    db.commit()
    return student


# ---------------------------------------------------------------------------
# Служебное
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health():
    mode = "mock" if llm._demo_mode() else "gigachat"
    return {"status": "ok", "llm": mode, "stages": len(STAGE_KEYS)}


# ---------------------------------------------------------------------------
# Auth: учитель
# ---------------------------------------------------------------------------
@app.post("/api/auth/register", response_model=TokenOut)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    login = body.login.strip().lower()
    if db.query(Teacher).filter(Teacher.login == login).first():
        raise HTTPException(409, "Этот логин уже занят")
    teacher = Teacher(login=login, pass_hash=security.hash_password(body.password))
    db.add(teacher)
    db.commit()
    token = security.new_token()
    db.add(TeacherSession(token=token, teacher_id=teacher.id))
    db.commit()
    return TokenOut(token=token, login=teacher.login)


@app.post("/api/auth/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    teacher = db.query(Teacher).filter(Teacher.login == body.login.strip().lower()).first()
    if not teacher or not security.verify_password(body.password, teacher.pass_hash):
        raise HTTPException(401, "Неверный логин или пароль")
    token = security.new_token()
    db.add(TeacherSession(token=token, teacher_id=teacher.id))
    db.commit()
    return TokenOut(token=token, login=teacher.login)


@app.get("/api/auth/me")
def me(teacher: Teacher = Depends(get_current_teacher)):
    return {"login": teacher.login}


# ---------------------------------------------------------------------------
# Проекты (учитель)
# ---------------------------------------------------------------------------
@app.post("/api/projects", response_model=ProjectOut)
def create_project(
    body: ProjectCreate,
    teacher: Teacher = Depends(get_current_teacher),
    db: Session = Depends(get_db),
):
    project = Project(
        teacher_id=teacher.id,
        title=body.title,
        description=body.description,
        requirements=body.requirements,
        structure=body.structure,
        deadline=body.deadline,
        token=security.new_token(24),
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@app.post("/api/teacher/extract-structure")
def extract_structure_endpoint(
    file: UploadFile = File(...),
    teacher: Teacher = Depends(get_current_teacher),
):
    """Извлекает структуру разделов из положения/методички школы (PDF/DOCX/TXT/MD).

    Учитель загружает документ → ИИ предлагает список разделов → учитель
    подтверждает/правит в форме создания проекта. Скан без текста → ошибка.
    """
    data = file.file.read()
    text = parsing.extract_text(file.filename or "dokument.txt", data)
    if not text or len(text.strip()) < 200:
        raise HTTPException(
            400,
            "Из файла не удалось извлечь текст (возможно, скан или картинка). "
            "Впиши разделы вручную в поле структуры.",
        )
    sections = llm.extract_structure(text)
    if not sections:
        raise HTTPException(
            502,
            "ИИ не смог выделить структуру из документа — впиши разделы вручную.",
        )
    return {"sections": sections}


@app.get("/api/projects", response_model=list[ProjectOut])
def list_projects(teacher: Teacher = Depends(get_current_teacher), db: Session = Depends(get_db)):
    return (
        db.query(Project)
        .filter(Project.teacher_id == teacher.id)
        .order_by(Project.created_at.desc())
        .all()
    )


def _attention_items(db: Session, teacher: Teacher) -> list[dict]:
    """Сигналы «требует внимания» — считаются автоматически, без кнопок учителя.

    Пороги: не заходил ≥3 дней; застрял на этапе (in_progress) ≥2 дней;
    ≥2 этапов «готово», а черновик пуст; сообщение >1500 символов (вброс готового).
    """
    now = datetime.utcnow()
    items: list[dict] = []
    projects = db.query(Project).filter(Project.teacher_id == teacher.id).all()
    for p in projects:
        students = db.query(Student).filter(Student.project_id == p.id).all()
        for st in students:
            base = {"project_id": p.id, "project_title": p.title, "nickname": st.nickname}

            # 1) давно не заходил
            last_msg = (
                db.query(func.max(Message.created_at))
                .filter(Message.student_id == st.id)
                .scalar()
            )
            last_src = (
                db.query(func.max(Source.created_at))
                .filter(Source.student_id == st.id)
                .scalar()
            )
            moments = [d for d in (last_msg, last_src, st.last_active) if d]
            last = max(moments) if moments else st.created_at
            idle_days = (now - last).days
            if idle_days >= 3:
                items.append(
                    {**base, "type": "idle", "icon": "🕐", "text": f"не заходил(а) {idle_days} дн."}
                )

            # 2) застрял на этапе
            stuck = (
                db.query(StageProgress)
                .filter(StageProgress.student_id == st.id, StageProgress.status == "in_progress")
                .all()
            )
            for sp in stuck:
                d_days = (now - sp.updated_at).days
                if d_days >= 2:
                    title = context.STAGE_TITLES.get(sp.stage_key, sp.stage_key)
                    items.append(
                        {**base, "type": "stuck", "icon": "📌",
                         "text": f"застрял(а) на этапе «{title}» {d_days} дн."}
                    )

            # 3) отмечает этапы, а черновик пуст
            done_count = (
                db.query(StageProgress)
                .filter(StageProgress.student_id == st.id, StageProgress.status == "done")
                .count()
            )
            draft = db.query(Draft).filter(Draft.student_id == st.id).first()
            if done_count >= 2 and not (draft and draft.content.strip()):
                items.append(
                    {**base, "type": "empty", "icon": "📄",
                     "text": f"уже {done_count} этапа готово, а черновик пуст"}
                )

            # 4) вброс готового текста одним сообщением
            last_user = (
                db.query(Message)
                .filter(Message.student_id == st.id, Message.role == "user")
                .order_by(Message.created_at.desc())
                .first()
            )
            if last_user and len(last_user.text) > 1500:
                items.append(
                    {**base, "type": "paste", "icon": "📋",
                     "text": f"последнее сообщение {len(last_user.text)} симв. — похоже на вброс готового текста"}
                )
    return items


@app.get("/api/teacher/attention")
def teacher_attention(
    teacher: Teacher = Depends(get_current_teacher),
    db: Session = Depends(get_db),
):
    return {"items": _attention_items(db, teacher)}


def _get_own_project(db: Session, teacher: Teacher, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project or project.teacher_id != teacher.id:
        raise HTTPException(404, "Проект не найден")
    return project


@app.get("/api/projects/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: int,
    teacher: Teacher = Depends(get_current_teacher),
    db: Session = Depends(get_db),
):
    return _get_own_project(db, teacher, project_id)


@app.get("/api/projects/{project_id}/students")
def project_students(
    project_id: int,
    teacher: Teacher = Depends(get_current_teacher),
    db: Session = Depends(get_db),
):
    """Прогресс класса: ученики + статусы этапов + активность."""
    project = _get_own_project(db, teacher, project_id)
    students = (
        db.query(Student)
        .filter(Student.project_id == project.id)
        .order_by(Student.nickname)
        .all()
    )
    out = []
    for st in students:
        rows = db.query(StageProgress).filter(StageProgress.student_id == st.id).all()
        progress = {r.stage_key: r.status for r in rows}
        out.append(
            {
                "id": st.id,
                "nickname": st.nickname,
                "last_active": st.last_active,
                "progress": stages_with_status(progress),
                "done_count": sum(1 for v in progress.values() if v == "done"),
            }
        )
    return {"project": ProjectOut.model_validate(project).model_dump(), "students": out}


@app.delete("/api/projects/{project_id}")
def delete_project(
    project_id: int,
    teacher: Teacher = Depends(get_current_teacher),
    db: Session = Depends(get_db),
):
    project = _get_own_project(db, teacher, project_id)
    db.delete(project)  # каскадно: FK с ON DELETE CASCADE см. примечание ниже
    db.commit()
    return {"deleted": project_id}


# ---------------------------------------------------------------------------
# Вход ученика (токен-ссылка, без регистрации)
# ---------------------------------------------------------------------------
@app.post("/api/join", response_model=JoinOut)
def join(body: JoinIn, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.token == body.token.strip()).first()
    if not project:
        raise HTTPException(404, "Проект не найден: проверь ссылку")
    nickname = body.nickname.strip()[:64]
    # Вернувшийся ученик: то же имя в том же проекте = тот же ученик (прогресс и чат на месте).
    # Сравниваем в Python: SQLite lower() не сворачивает кириллицу.
    classmates = db.query(Student).filter(Student.project_id == project.id).all()
    student = next(
        (s for s in classmates if s.nickname.strip().casefold() == nickname.casefold()), None
    )
    if not student:
        student = Student(
            project_id=project.id,
            nickname=nickname,
            token=security.new_token(24),
        )
        db.add(student)
        db.commit()
        db.refresh(student)
    return JoinOut(
        student_token=student.token,
        nickname=student.nickname,
        project=ProjectOut.model_validate(project),
    )


# ---------------------------------------------------------------------------
# Ученик: проект, чеклист, чат, источники, черновик
# ---------------------------------------------------------------------------
@app.get("/api/student/project")
def student_project(student: Student = Depends(get_current_student), db: Session = Depends(get_db)):
    project = db.get(Project, student.project_id)
    rows = db.query(StageProgress).filter(StageProgress.student_id == student.id).all()
    progress = {r.stage_key: r.status for r in rows}
    return {
        "project": ProjectOut.model_validate(project).model_dump(),
        "nickname": student.nickname,
        "stages": stages_with_status(progress),
        "quotas": limits.quotas(db, student.token),
        "llm_mode": "mock" if llm._demo_mode() else "gigachat",
    }


@app.post("/api/student/stage")
def set_stage(
    body: StageStatusIn,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    if body.stage_key not in STAGE_KEYS:
        raise HTTPException(400, "Неизвестный этап")
    row = (
        db.query(StageProgress)
        .filter(StageProgress.student_id == student.id, StageProgress.stage_key == body.stage_key)
        .first()
    )
    if row:
        row.status = body.status
    else:
        db.add(StageProgress(student_id=student.id, stage_key=body.stage_key, status=body.status))
    db.commit()
    return {"stage_key": body.stage_key, "status": body.status}


# Фильтры фасилитации вынесены в app/filters.py (без зависимостей — импортируют и сервер, и тесты)
from app.filters import _bad_reply, _ready_goal, _ready_material  # noqa: F401


@app.post("/api/student/chat", response_model=ChatOut)
def chat(
    body: ChatIn,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    if body.stage_key not in STAGE_KEYS:
        raise HTTPException(400, "Неизвестный этап")
    limits.check_limits(db, student.token)

    project = db.get(Project, student.project_id)

    # история ученика для LLM
    history = (
        db.query(Message)
        .filter(Message.student_id == student.id)
        .order_by(Message.created_at.desc())
        .limit(12)
        .all()
    )
    history = list(reversed(history))

    ctx = context.build_context(db, student, project, body.stage_key)
    first_name = student.nickname.strip().split()[0]
    ctx += (
        f"\nИмя ученика: {first_name}. Используй ТОЛЬКО это имя: начинай ответ с "
        f"«{first_name}, …» максимум один раз, дальше — просто «ты». "
        "Другие имена в ответах ЗАПРЕЩЕНЫ — не бери их из примеров и не придумывай. "
        "ЗАПРЕЩЕНЫ конструкции «вопросы для [имя]», «задания для [имя]», «для [имя]:». "
        "Если по имени непонятен пол — нейтральные формы («ты», «твой»); если понятен — "
        "согласуй по роду. Не спрашивай и не уточняй пол и имя отдельно, не обсуждай имя, "
        "без фамилии."
    )

    db.add(Message(student_id=student.id, stage_key=body.stage_key, role="user", text=body.message))
    db.commit()

    user_turns = [{"role": m.role, "text": m.text} for m in history] + [
        {"role": "user", "text": body.message}
    ]
    try:
        reply, tokens = llm.chat(user_turns, context=ctx)
        bad = _bad_reply(reply, body.message)
        if bad:
            # одна повторная попытка с корректировкой по типу нарушения
            hints = []
            if "goal" in bad:
                hints.append(
                    "готовые цели/гипотезы запрещены: не формулируй цель сам — попроси ученика "
                    "написать СВОЙ вариант и скажи, что проверишь его"
                )
            if "material" in bad:
                hints.append(
                    "готовые анкеты, списки вопросов и шаблоны запрещены: вместо этого назови "
                    "3–5 ТЕМ, про что спросить (часы в сетях, частота встреч, настроение), "
                    "и предложи собрать вопросы вместе"
                )
            corrected, tokens2 = llm.chat(
                user_turns
                + [
                    {"role": "assistant", "text": reply},
                    {
                        "role": "user",
                        "text": "Ты нарушил главное правило: " + "; ".join(hints) + ". Исправь ответ.",
                    },
                ],
                context=ctx,
            )
            tokens += tokens2
            bad2 = _bad_reply(corrected, body.message)
            if "goal" in bad2:
                reply = random.choice(
                    [
                        "Прежде чем двигаться дальше: напиши цель своими словами, хотя бы одним "
                        "предложением — я поправлю формулировку вместе с тобой.",
                        "Готовый вариант я не дам — в этом весь смысл. Опиши одной-двумя "
                        "фразами, что хочешь изучить, и мы доработаем.",
                        "Здесь ты главный: сформулируй цель сам (с моими вопросами это "
                        "проще, чем кажется) — проверю и подскажу, что уточнить.",
                    ]
                )
            elif "material" in bad2:
                reply = (
                    "Готовую анкету не дам — это должна быть твоя работа. Сначала назови 3–5 ТЕМ, "
                    "про что спросить (часы в сетях, частота встреч, настроение) — из тем соберём "
                    "вопросы вместе."
                )
            else:
                reply = corrected
    except llm.LLMError as e:
        raise HTTPException(502, f"ИИ-сервис вернул ошибку: {e}")
    except Exception:
        raise HTTPException(502, "ИИ-сервис временно недоступен, попробуй ещё раз чуть позже")

    db.add(Message(student_id=student.id, stage_key=body.stage_key, role="assistant", text=reply))
    limits.record_usage(db, student.token, tokens)
    db.commit()

    return ChatOut(reply=reply, quotas=limits.quotas(db, student.token))


@app.get("/api/student/messages")
def messages(
    stage_key: str = "",
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    q = db.query(Message).filter(Message.student_id == student.id)
    if stage_key:
        q = q.filter(Message.stage_key == stage_key)
    rows = q.order_by(Message.created_at).limit(200).all()
    return [
        {"role": m.role, "text": m.text, "stage_key": m.stage_key, "created_at": m.created_at}
        for m in rows
    ]


@app.post("/api/student/sources")
async def upload_source(
    file: UploadFile = File(...),
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    from app.models import Source

    data = await file.read()
    if len(data) > config.MAX_SOURCE_BYTES:
        raise HTTPException(413, "Файл больше 10 МБ")
    try:
        text = parsing.extract_text(file.filename or "file.bin", data)
    except ValueError as e:
        raise HTTPException(400, str(e))

    from app import config as _c

    if len(text) > _c.MAX_SOURCE_CHARS:
        text = text[: _c.MAX_SOURCE_CHARS] + "\n…(файл обрезан для работы агента)"

    src = Source(student_id=student.id, filename=file.filename or "file.bin", mime=file.content_type or "", parsed_text=text)
    db.add(src)
    db.commit()
    return {"filename": src.filename, "chars": len(text), "preview": text[:300]}


@app.get("/api/student/sources")
def list_sources(student: Student = Depends(get_current_student), db: Session = Depends(get_db)):
    from app.models import Source

    rows = db.query(Source).filter(Source.student_id == student.id).order_by(Source.created_at.desc()).all()
    return [{"id": s.id, "filename": s.filename, "chars": len(s.parsed_text or ""), "created_at": s.created_at} for s in rows]


@app.get("/api/student/draft", response_model=DraftOut)
def get_draft(student: Student = Depends(get_current_student), db: Session = Depends(get_db)):
    draft = db.query(Draft).filter(Draft.student_id == student.id).first()
    if not draft:
        return DraftOut(content="", version=0, updated_at=None)
    return draft


@app.post("/api/student/draft", response_model=DraftOut)
def save_draft(
    body: DraftIn,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    draft = db.query(Draft).filter(Draft.student_id == student.id).first()
    if not draft:
        draft = Draft(student_id=student.id, content=body.content, version=1)
        db.add(draft)
    else:
        draft.content = body.content
        draft.version += 1
    db.commit()
    db.refresh(draft)
    return draft


# ============ Проверка черновика и замечания агента ============


@app.post("/api/student/draft/check")
def check_draft(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """Агент проверяет черновик: логика, полнота, оформление → сохраняет замечания."""
    limits.check_limits(db, student.token)
    draft = db.query(Draft).filter(Draft.student_id == student.id).first()
    if not draft or not draft.content.strip():
        raise HTTPException(400, "Черновик пуст — напиши текст и проверь ещё раз")

    project = db.get(Project, student.project_id)
    ctx = context.build_context(db, student, project, "check")
    request_text = (
        "Проверь черновик проекта. Дай 3–5 конкретных замечаний: логика рассуждения, "
        "полнота (пропуски, незакрытые вопросы), оформление. Каждое замечание — с новой строки, "
        "начни с номера. Не переписывай текст и не пиши общих слов."
    )
    try:
        reply, tokens = llm.chat(
            [{"role": "user", "text": request_text}],
            context=ctx + "\n\nЧЕРНОВИК УЧЕНИКА:\n" + draft.content[:6000],
        )
    except llm.LLMError as e:
        raise HTTPException(502, f"ИИ-сервис вернул ошибку: {e}")
    except Exception:
        raise HTTPException(502, "ИИ-сервис временно недоступен, попробуй ещё раз чуть позже")

    lines = [ln.strip() for ln in reply.splitlines() if ln.strip()][:8]
    remarks = []
    for ln in lines:
        r = Remark(student_id=student.id, rtype="logic", text=ln[:1000])
        db.add(r)
        remarks.append(r)
    limits.record_usage(db, student.token, tokens, endpoint="check")
    db.commit()
    return {
        "remarks": [
            {"id": r.id, "text": r.text, "resolved": r.resolved, "created_at": r.created_at}
            for r in remarks
        ],
        "quotas": limits.quotas(db, student.token),
    }


@app.get("/api/student/remarks")
def list_remarks(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Remark)
        .filter(Remark.student_id == student.id)
        .order_by(Remark.created_at.desc())
        .limit(30)
        .all()
    )
    return [
        {"id": r.id, "rtype": r.rtype, "text": r.text, "resolved": r.resolved, "created_at": r.created_at}
        for r in rows
    ]


@app.post("/api/student/remarks/{remark_id}/resolve")
def resolve_remark(
    remark_id: int,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    r = db.get(Remark, remark_id)
    if not r or r.student_id != student.id:
        raise HTTPException(404, "Замечание не найдено")
    r.resolved = 1
    db.commit()
    return {"id": r.id, "resolved": 1}


# ============ Саммари для учителя ============


@app.get("/api/projects/{project_id}/students/{student_id}/messages")
def teacher_view_messages(
    project_id: int,
    student_id: int,
    teacher: Teacher = Depends(get_current_teacher),
    db: Session = Depends(get_db),
):
    """Полная переписка ученика с агентом — для контроля учителем."""
    _get_own_project(db, teacher, project_id)
    student = db.get(Student, student_id)
    if not student or student.project_id != project_id:
        raise HTTPException(404, "Ученик не найден")
    rows = (
        db.query(Message)
        .filter(Message.student_id == student_id)
        .order_by(Message.created_at.asc())
        .limit(300)
        .all()
    )
    return {
        "messages": [
            {"role": r.role, "text": r.text, "created_at": r.created_at.isoformat()}
            for r in rows
        ]
    }


@app.post("/api/projects/{project_id}/summary")
def make_summary(
    project_id: int,
    body: SummaryIn,
    teacher: Teacher = Depends(get_current_teacher),
    db: Session = Depends(get_db),
):
    """Генерирует сводку для учителя: этапы, активность, где застрял, рекомендация."""
    project = _get_own_project(db, teacher, project_id)
    student = db.get(Student, body.student_id)
    if not student or student.project_id != project.id:
        raise HTTPException(404, "Ученик не найден")
    tkey = f"teacher:{teacher.id}"  # у Teacher нет token — квоты считаем по ключу учителя
    limits.check_limits(db, tkey)

    rows = db.query(StageProgress).filter(StageProgress.student_id == student.id).all()
    progress = {r.stage_key: r.status for r in rows}
    stages_line = (
        ", ".join(f"{k}={v}" for k, v in progress.items()) or "этапы ещё не отмечены"
    )
    msgs = (
        db.query(Message)
        .filter(Message.student_id == student.id)
        .order_by(Message.created_at.desc())
        .limit(10)
        .all()
    )
    msgs = list(reversed(msgs))
    msgs_line = "\n".join(f"{m.role}: {m.text[:200]}" for m in msgs) or "сообщений нет"
    draft = db.query(Draft).filter(Draft.student_id == student.id).first()
    draft_line = (draft.content[:1500] if draft and draft.content.strip() else "пусто")

    data = (
        f"Ученик: {student.nickname}\nЭтапы: {stages_line}\n"
        f"Последние сообщения:\n{msgs_line}\nЧерновик (фрагмент):\n{draft_line}"
    )
    try:
        reply, tokens = llm.chat(
            [{"role": "user", "text": (
                "Сделай краткую сводку для учителя (до 120 слов): кто на каком этапе, что сделано, "
                "где застрял, одна рекомендация. По делу, без воды."
            )}],
            context=data,
        )
    except llm.LLMError as e:
        raise HTTPException(502, f"ИИ-сервис вернул ошибку: {e}")
    except Exception:
        raise HTTPException(502, "ИИ-сервис временно недоступен, попробуй ещё раз чуть позже")

    s = Summary(project_id=project.id, student_id=student.id, text=reply)
    db.add(s)
    limits.record_usage(db, tkey, tokens, endpoint="summary")
    db.commit()
    return {"id": s.id, "student_id": student.id, "text": s.text, "created_at": s.created_at}


@app.get("/api/projects/{project_id}/summaries")
def list_summaries(
    project_id: int,
    student_id: int = 0,
    teacher: Teacher = Depends(get_current_teacher),
    db: Session = Depends(get_db),
):
    project = _get_own_project(db, teacher, project_id)
    q = db.query(Summary).filter(Summary.project_id == project.id)
    if student_id:
        q = q.filter(Summary.student_id == student_id)
    rows = q.order_by(Summary.created_at.desc()).limit(50).all()
    return [
        {"id": s.id, "student_id": s.student_id, "text": s.text, "created_at": s.created_at}
        for s in rows
    ]


# ============ Экспорт PDF и статистика ============


@app.get("/api/student/export/pdf")
def export_pdf(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """PDF-экспорт проекта: этапы, черновик, замечания, библиография."""
    from app.export import build_project_pdf

    project = db.get(Project, student.project_id)
    rows = db.query(StageProgress).filter(StageProgress.student_id == student.id).all()
    progress = {r.stage_key: r.status for r in rows}
    stages = stages_with_status(progress)
    draft = db.query(Draft).filter(Draft.student_id == student.id).first()
    remarks = (
        db.query(Remark)
        .filter(Remark.student_id == student.id)
        .order_by(Remark.created_at.asc())
        .all()
    )
    sources = (
        db.query(Source)
        .filter(Source.student_id == student.id)
        .order_by(Source.created_at.asc())
        .all()
    )
    pdf_bytes = build_project_pdf(
        project_title=project.title,
        nickname=student.nickname,
        stages=stages,
        draft_text=draft.content if draft else "",
        remarks=[{"text": r.text, "resolved": r.resolved} for r in remarks],
        sources=[{"filename": s.filename, "created_at": s.created_at} for s in sources],
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="project_{student.id}.pdf"'},
    )


@app.get("/api/projects/{project_id}/report/pdf")
def teacher_report_pdf(
    project_id: int,
    teacher: Teacher = Depends(get_current_teacher),
    db: Session = Depends(get_db),
):
    """Отчёт учителя в PDF: проект, прогресс всех учеников, последние сводки."""
    from app.export import build_teacher_report_pdf

    project = _get_own_project(db, teacher, project_id)
    students = (
        db.query(Student)
        .filter(Student.project_id == project.id)
        .order_by(Student.nickname)
        .all()
    )
    students_data = []
    for st in students:
        rows = db.query(StageProgress).filter(StageProgress.student_id == st.id).all()
        progress = {r.stage_key: r.status for r in rows}
        stages = stages_with_status(progress)
        last = (
            db.query(Message)
            .filter(Message.student_id == st.id)
            .order_by(Message.created_at.desc())
            .first()
        )
        students_data.append(
            {
                "nickname": st.nickname,
                "done": sum(1 for s in stages if s["status"] == "done"),
                "stages": [(s["title"], s["status"]) for s in stages],
                "last_activity": last.created_at if last else None,
            }
        )
    names = {st.id: st.nickname for st in students}
    last_summaries = (
        db.query(Summary)
        .filter(Summary.project_id == project.id)
        .order_by(Summary.created_at.desc())
        .limit(5)
        .all()
    )
    summaries_data = [
        {
            "nickname": names.get(sm.student_id, f"#{sm.student_id}"),
            "created_at": sm.created_at,
            "text": sm.text,
        }
        for sm in last_summaries
    ]
    pdf_bytes = build_teacher_report_pdf(
        project_title=project.title,
        project_description=project.description or "",
        teacher_login=teacher.login,
        students=students_data,
        summaries=summaries_data,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="report_project_{project.id}.pdf"'},
    )


@app.get("/api/projects/{project_id}/stats")
def project_stats(
    project_id: int,
    teacher: Teacher = Depends(get_current_teacher),
    db: Session = Depends(get_db),
):
    project = _get_own_project(db, teacher, project_id)
    students = db.query(Student).filter(Student.project_id == project.id).all()
    day_start = datetime.utcnow() - timedelta(days=1)
    out = []
    for st in students:
        req_total = (
            db.query(Usage).filter(Usage.user_key == st.token).count()
        )
        req_day = (
            db.query(Usage)
            .filter(Usage.user_key == st.token, Usage.created_at >= day_start)
            .count()
        )
        progress_rows = (
            db.query(StageProgress).filter(StageProgress.student_id == st.id).all()
        )
        done = sum(1 for r in progress_rows if r.status == "done")
        out.append(
            {
                "id": st.id,
                "nickname": st.nickname,
                "requests_today": req_day,
                "requests_total": req_total,
                "stages_done": done,
                "last_active": st.last_active,
            }
        )
    return {
        "limits": {
            "per_min": config.LLM_LIMIT_PER_MIN,
            "per_day": config.LLM_LIMIT_PER_DAY,
        },
        "students": out,
    }
