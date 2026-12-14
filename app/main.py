# -*- coding: utf-8 -*-
"""FastAPI-приложение «Агент сопровождения проектной работы» — ядро MVP.

Маршруты:
- /api/auth/*    — регистрация и вход учителя
- /api/projects  — CRUD проектов (учитель)
- /api/join      — вход ученика по токен-ссылке (без регистрации)
- /api/student/* — чеклист, чат с агентом, источники, черновик, квоты
- /api/health    — статус сервиса (режим LLM, версия)
"""
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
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
    TokenOut,
)
from app.models import Draft, Message, Project, StageProgress, Student, Teacher, TeacherSession
from app.stages import STAGE_KEYS, stages_with_status

app = FastAPI(title="Агент сопровождения проектной работы", version="0.1.0")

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
        deadline=body.deadline,
        token=security.new_token(24),
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@app.get("/api/projects", response_model=list[ProjectOut])
def list_projects(teacher: Teacher = Depends(get_current_teacher), db: Session = Depends(get_db)):
    return (
        db.query(Project)
        .filter(Project.teacher_id == teacher.id)
        .order_by(Project.created_at.desc())
        .all()
    )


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
    student = Student(
        project_id=project.id,
        nickname=body.nickname.strip()[:64],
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

    db.add(Message(student_id=student.id, stage_key=body.stage_key, role="user", text=body.message))
    db.commit()

    try:
        reply, tokens = llm.chat(
            [{"role": m.role, "text": m.text} for m in history] + [{"role": "user", "text": body.message}],
            context=ctx,
        )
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
