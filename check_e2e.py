# -*- coding: utf-8 -*-
"""Сквозной e2e-тест API: полный путь «учитель → ученик → PDF → отчёт».

Запуск:
    1) терминал 1:  export LLM_MOCK=1 && uvicorn app.main:app --port 8000
    2) терминал 2:  python check_e2e.py            (или python check_e2e.py http://localhost:8011)

Проверяет механику без реального ИИ: маршруты, валидации, лимиты, PDF.
Реальное поведение ИИ тестируется отдельно: check_provocations.py (нужен ключ в .env).
"""
import io
import json
import sys
import urllib.error
import urllib.request
import uuid

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
PASS = 0
FAIL = 0


def req(method, path, token=None, body=None, raw=None, content_type="application/json"):
    url = BASE + path
    data = None
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if raw is not None:
        data = raw
        headers["Content-Type"] = content_type
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


def j(status, data):
    return status == 200 and json.loads(data)


def main():
    print(f"== e2e @ {BASE} ==")
    suffix = uuid.uuid4().hex[:8]

    # --- учитель ---
    st, data = req("POST", "/api/auth/register", body={"login": f"e2e_{suffix}", "password": "secret1"})
    check("регистрация учителя", j(st, data))
    t_token = json.loads(data)["token"]

    st, data = req("POST", "/api/auth/register", body={"login": "x", "password": "y"})
    check("валидация логина (<3 символов) → 422", st == 422, f"got {st}")

    st, data = req("POST", "/api/auth/login", body={"login": f"e2e_{suffix}", "password": "wrong"})
    check("неверный пароль → 401", st == 401, f"got {st}")

    # --- проект ---
    st, data = req("POST", "/api/projects", token=t_token,
                   body={"title": "e2e: Соцсети и подростки", "description": "Тестовый проект"})
    check("создание проекта", j(st, data))
    project = json.loads(data)
    p_id, p_token = project["id"], project["token"]

    st, data = req("POST", "/api/projects", token="garbage", body={"title": "х", "description": ""})
    check("чужой токен учителя → отказ", st in (401, 403, 404), f"got {st}")

    # --- ученики ---
    st, data = req("POST", "/api/join", body={"token": p_token, "nickname": "Саша Тестов"})
    check("вход ученика по ссылке", j(st, data))
    s1 = json.loads(data)["student_token"]

    st, data = req("POST", "/api/join", body={"token": p_token, "nickname": "  сАша тестов "})
    check("повторный вход тем же именем = тот же ученик", j(st, data) and json.loads(data)["student_token"] == s1)

    st, data = req("POST", "/api/join", body={"token": p_token, "nickname": "Маша Другая"})
    s2 = json.loads(data)["student_token"]
    check("другое имя = другой ученик", s2 != s1)

    st, data = req("POST", "/api/join", body={"token": "nope", "nickname": "X"})
    check("битая ссылка проекта → 404", st == 404, f"got {st}")

    # --- чеклист и этапы ---
    st, data = req("GET", "/api/student/project", token=s1)
    check("кабинет ученика (этапы, квоты)", j(st, data) and len(json.loads(data)["stages"]) == 7)
    st, data = req("GET", "/api/student/project", token="bad")
    check("чужой/битый токен ученика → 401", st == 401, f"got {st}")

    st, data = req("POST", "/api/student/stage", token=s1, body={"stage_key": "goal", "status": "done"})
    check("отметка этапа", j(st, data))

    # --- чат + лимиты ---
    st, data = req("POST", "/api/student/chat", token=s1,
                   body={"stage_key": "goal", "message": "Помоги сформулировать цель проекта"})
    check("чат (ответ агента)", j(st, data))

    st, data = req("GET", "/api/student/messages", token=s1)
    check("история сообщений", j(st, data) and len(json.loads(data)) >= 2)

    st, data = req("POST", "/api/student/chat", token=s1,
                   body={"stage_key": "goal", "message": "x" * 2001})
    check("сообщение >2000 символов → 422", st == 422, f"got {st}")

    # --- источники ---
    file_bytes = "Источник: 68% подростков признают замену живых встреч; 2,5 часа в день.".encode()
    boundary = "----e2eboundary"
    raw = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"источник.txt\"\r\n"
        f"Content-Type: text/plain\r\n\r\n"
    ).encode() + file_bytes + f"\r\n--{boundary}--\r\n".encode()
    st, data = req("POST", "/api/student/sources", token=s1, raw=raw,
                   content_type=f"multipart/form-data; boundary={boundary}")
    check("загрузка источника.txt", j(st, data))
    st, data = req("GET", "/api/student/sources", token=s1)
    check("список источников", j(st, data) and len(json.loads(data)) >= 1)

    # --- черновик, проверка, замечания ---
    st, data = req("POST", "/api/student/draft", token=s1,
                   body={"content": "Цель: выяснить влияние соцсетей. Гипотеза: больше времени — меньше встреч."})
    check("сохранение черновика", j(st, data))
    st, data = req("POST", "/api/student/draft", token=s1, body={"content": "ы" * 100_001})
    check("черновик >100 000 символов → 422", st == 422, f"got {st}")

    st, data = req("POST", "/api/student/draft/check", token=s1, body={"stage_key": "check"})
    check("проверка у агента (замечания)", j(st, data))
    st, data = req("GET", "/api/student/remarks", token=s1)
    remarks = json.loads(data) if j(st, data) else []
    check("список замечаний", len(remarks) >= 1)
    if remarks:
        st, data = req("POST", f"/api/student/remarks/{remarks[0]['id']}/resolve", token=s1)
        check("принятие замечания", j(st, data))

    # --- PDF ученика ---
    st, data = req("GET", "/api/student/export/pdf", token=s1)
    check("PDF ученика (%PDF-)", st == 200 and data[:5] == b"%PDF-", f"got {st}")

    # --- кабинет учителя ---
    st, data = req("GET", f"/api/projects/{p_id}/students", token=t_token)
    students = json.loads(data)["students"] if j(st, data) else []
    check("список учеников {project, students}", j(st, data) and len(students) == 2)

    sid = students[0]["id"] if students else 0
    st, data = req("POST", f"/api/projects/{p_id}/summary", token=t_token, body={"student_id": sid})
    ok_summary = j(st, data)
    st, data = req("GET", f"/api/projects/{p_id}/summaries", token=t_token)
    check("сводки: создание + список", ok_summary and j(st, data))

    st, data = req("GET", f"/api/projects/{p_id}/report/pdf", token=t_token)
    check("Отчёт учителя PDF (%PDF-)", st == 200 and data[:5] == b"%PDF-", f"got {st}")

    st, data = req("GET", f"/api/projects/{p_id}/stats", token=t_token)
    check("статистика", j(st, data))

    st2, data2 = req("GET", f"/api/projects/{p_id}/students", token="bad")
    check("ученический токен не читает кабинет учителя", st2 in (401, 403, 404), f"got {st2}")

    # --- лимиты: В САМОМ КОНЦЕ, чтобы выжечь квоту не мешая остальным тестам ---
    last_status = 200
    for i in range(6):
        last_status, _ = req("POST", "/api/student/chat", token=s1,
                             body={"stage_key": "goal", "message": f"лимит-тест {i}"})
    check("лимит 6/мин: 7-й запрос → 429", last_status == 429, f"got {last_status}")

    print(f"\nИТОГО: {PASS} OK, {FAIL} ошибок")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
