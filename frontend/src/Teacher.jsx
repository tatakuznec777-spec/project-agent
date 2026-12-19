import { Fragment, useEffect, useState } from "react";
import { api, download } from "./api";

function Dots({ progress }) {
  const order = ["goal", "plan", "sources", "draft", "check", "format", "defense"];
  const byKey = Object.fromEntries((progress || []).map((s) => [s.key, s.status]));
  return (
    <span className="dots" title="Прогресс по 7 этапам">
      {order.map((k) => (
        <span key={k} className={`dot ${byKey[k] || ""}`} />
      ))}
    </span>
  );
}

function ProjectView({ token, project, onBack, attention = [] }) {
  const [students, setStudents] = useState([]);
  const [stats, setStats] = useState(null);
  const [summaries, setSummaries] = useState([]);
  const [past, setPast] = useState([]);
  const [showPast, setShowPast] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [chatFor, setChatFor] = useState(null); // id ученика с раскрытой перепиской
  const [chatMsgs, setChatMsgs] = useState([]);
  const [chatLoading, setChatLoading] = useState(false);
  const link = `${window.location.origin}/p/${project.token}`;

  async function load() {
    try {
      const s = await api(`/api/projects/${project.id}/students`, { token });
      setStudents(s.students || []);
      const st = await api(`/api/projects/${project.id}/stats`, { token });
      setStats(st);
      const sm = await api(`/api/projects/${project.id}/summaries`, { token });
      setPast(sm || []);
    } catch (e) {
      setError(e.message);
    }
  }
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project.id]);

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Скопируй ссылку вручную из поля ниже");
    }
  }

  async function makeSummary(student) {
    setBusyId(student.id);
    setError("");
    try {
      const r = await api(`/api/projects/${project.id}/summary`, {
        method: "POST",
        token,
        body: { student_id: student.id },
      });
      setSummaries([r]); // экран чистится: видна только свежая сводка
      setShowPast(false);
      setTimeout(
        () => document.getElementById("summaries")?.scrollIntoView({ behavior: "smooth", block: "start" }),
        60
      );
    } catch (e) {
      setError(e.message);
    } finally {
      setBusyId(null);
    }
  }

  const nameOf = (id) => (students.find((s) => s.id === id) || {}).nickname || `#${id}`;

  async function toggleChat(s) {
    if (chatFor === s.id) {
      setChatFor(null);
      setChatMsgs([]);
      return;
    }
    setChatFor(s.id);
    setChatMsgs([]);
    setChatLoading(true);
    try {
      const r = await api(`/api/projects/${project.id}/students/${s.id}/messages`, { token });
      setChatMsgs(r.messages || []);
    } catch (e) {
      setError(e.message);
    } finally {
      setChatLoading(false);
    }
  }

  return (
    <div>
      <div className="row between" style={{ marginBottom: 12 }}>
        <button className="btn ghost sm" onClick={onBack}>← Все проекты</button>
        <span className="chip">{students.length} ученик(ов)</span>
      </div>

      {attention.length > 0 && (
        <div
          className="card"
          style={{ marginBottom: 14, background: "var(--orange-l)", borderColor: "var(--orange)" }}
        >
          <b>⚠ Требует внимания</b>
          <div style={{ marginTop: 6 }}>
            {attention.map((a, i) => (
              <div key={i} className="small" style={{ padding: "3px 0" }}>
                <b>{a.nickname}</b> — {a.icon} {a.text}
              </div>
            ))}
          </div>
          <div className="small muted" style={{ marginTop: 6 }}>
            Считается автоматически при открытии кабинета: не заходил ≥3 дн., застрял на этапе ≥2 дн.,
            этапы «готово» при пустом черновике, вброс длинного текста.
          </div>
        </div>
      )}

      <div className="card">
        <h2>{project.title}</h2>
        {project.description && <p className="muted small">{project.description}</p>}
        <label>Персональная ссылка для учеников (вход без пароля)</label>
        <div className="linkbox">{link}</div>
        <div className="row" style={{ marginTop: 10 }}>
          <button className="btn" onClick={copyLink}>{copied ? "Скопировано ✓" : "Скопировать ссылку"}</button>
          <button className="btn ghost" onClick={() => window.open(`${link}?fresh=1`, "_blank")}>Открыть как ученик</button>
          <button
            className="btn ghost"
            onClick={async () => {
              try {
                await download(`/api/projects/${project.id}/report/pdf`, token, "отчёт_проекта.pdf");
              } catch (e) {
                setError(e.message);
              }
            }}
          >
            ⬇ Отчёт PDF
          </button>
        </div>
      </div>

      {error && <div className="err">{error}</div>}

      <div className="card">
        <h3>Прогресс и действия</h3>
        <table className="table">
          <thead>
            <tr>
              <th>Ученик</th>
              <th>Этапы</th>
              <th>Готово</th>
              <th>Запросов сегодня</th>
              <th>Активность</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {students.map((s) => {
              const stRow = (stats?.students || []).find((x) => x.id === s.id) || {};
              return (
                <Fragment key={s.id}>
                <tr>
                  <td><b>{s.nickname}</b></td>
                  <td><Dots progress={s.progress} /></td>
                  <td>{stRow.stages_done ?? s.done_count}/7</td>
                  <td>{stRow.requests_today ?? "—"} / {stats?.limits?.per_day ?? 80}</td>
                  <td className="small muted">{s.last_active ? new Date(s.last_active).toLocaleString("ru-RU") : "—"}</td>
                  <td>
                    <button
                      className="btn orange sm"
                      disabled={busyId === s.id}
                      onClick={() => makeSummary(s)}
                    >
                      {busyId === s.id ? "Генерация…" : "Сводка"}
                    </button>
                    <button
                      className="btn sm"
                      style={{ marginLeft: 6 }}
                      onClick={() => toggleChat(s)}
                      title="Переписка ученика с агентом"
                    >
                      💬 Чат
                    </button>
                  </td>
                </tr>
                {chatFor === s.id && (
                  <tr>
                    <td colSpan={6} style={{ background: "#f6f8fa", padding: "10px 14px" }}>
                      <div className="small muted" style={{ marginBottom: 6 }}>
                        Переписка с агентом
                        {chatLoading ? " — загружаю…" : ` — ${chatMsgs.length} сообщ.`}
                        {" "}· видит только учитель
                      </div>
                      <div style={{ maxHeight: 340, overflowY: "auto" }}>
                        {chatMsgs.map((m, i) => (
                          <div key={i} style={{ margin: "7px 0" }}>
                            <span
                              className="chip"
                              style={{
                                marginRight: 8,
                                background: m.role === "user" ? "var(--sky)" : "var(--green)",
                              }}
                            >
                              {m.role === "user" ? s.nickname : "агент"}
                            </span>
                            <span className="small" style={{ whiteSpace: "pre-wrap" }}>
                              {m.text}
                            </span>
                          </div>
                        ))}
                        {!chatLoading && !chatMsgs.length && (
                          <span className="small muted">Сообщений пока нет.</span>
                        )}
                      </div>
                    </td>
                  </tr>
                )}
                </Fragment>
              );
            })}
            {!students.length && (
              <tr><td colSpan={6} className="muted">Пока нет учеников — отправь ссылку классу</td></tr>
            )}
          </tbody>
        </table>
        {stats && (
          <p className="small muted" style={{ marginTop: 8 }}>
            Лимиты ИИ: {stats.limits.per_min} запросов/мин · {stats.limits.per_day}/день на ученика
          </p>
        )}
      </div>

      <div className="card">
        <h3 id="summaries">Сводки для учителя</h3>
        {!summaries.length && !showPast && (
          <p className="muted small">Нажми «Сводка» у ученика — агент подготовит отчёт: где застрял и что делать дальше.</p>
        )}
        {summaries.map((s) => (
          <div key={s.id} className="summary-box">
            <b>{nameOf(s.student_id)}</b> · {new Date(s.created_at).toLocaleString("ru-RU")}
            <div style={{ marginTop: 6 }}>{s.text}</div>
          </div>
        ))}
        {past.length > 0 && (
          <>
            <button
              className="btn ghost sm"
              style={{ marginTop: 8 }}
              onClick={() => setShowPast((v) => !v)}
            >
              {showPast ? "Скрыть предыдущие" : `Показать предыдущие (${past.length})`}
            </button>
            {showPast &&
              past.map((s) => (
                <div key={s.id} className="summary-box">
                  <b>{nameOf(s.student_id)}</b> · {new Date(s.created_at).toLocaleString("ru-RU")}
                  <div style={{ marginTop: 6 }}>{s.text}</div>
                </div>
              ))}
          </>
        )}
      </div>
    </div>
  );
}

// Дефолтный шаблон разделов — из «Образца оформления» школы (учитель правит)
const DEFAULT_SECTIONS = [
  "Актуальность",
  "Проблема",
  "Гипотеза",
  "Цель",
  "Задачи",
  "Методы",
  "Ожидаемые результаты",
  "Основная часть",
  "Глава 1",
  "Вывод к главе 1",
  "Глава 2",
  "Вывод к главе 2",
  "Заключение",
].join("\n");

export default function Teacher() {
  const [token, setToken] = useState(localStorage.getItem("pa_t") || "");
  const [me, setMe] = useState(null);
  const [mode, setMode] = useState("login");
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const [projects, setProjects] = useState([]);
  const [openId, setOpenId] = useState(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [structure, setStructure] = useState(DEFAULT_SECTIONS);
  const [extracting, setExtracting] = useState(false);
  const [extractMsg, setExtractMsg] = useState("");
  const [creating, setCreating] = useState(false);
  const [attention, setAttention] = useState([]);

  useEffect(() => {
    if (!token) return;
    api("/api/auth/me", { token })
      .then(setMe)
      .catch(() => {
        localStorage.removeItem("pa_t");
        setToken("");
      });
  }, [token]);

  useEffect(() => {
    if (!me) return;
    api("/api/projects", { token })
      .then(setProjects)
      .catch((e) => setError(e.message));
    api("/api/teacher/attention", { token })
      .then((d) => setAttention(d.items || []))
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me]);

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const path = mode === "login" ? "/api/auth/login" : "/api/auth/register";
      const r = await api(path, { method: "POST", body: { login, password } });
      localStorage.setItem("pa_t", r.token);
      setToken(r.token);
    } catch (e2) {
      setError(e2.message);
    } finally {
      setBusy(false);
    }
  }

  async function extractStructure(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setExtracting(true);
    setError("");
    setExtractMsg("");
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api("/api/teacher/extract-structure", { method: "POST", token, form: fd });
      setStructure(r.sections.join("\n"));
      setExtractMsg(`Нашёл ${r.sections.length} разделов — проверь и поправь при необходимости.`);
    } catch (e2) {
      setError(e2.message);
    } finally {
      setExtracting(false);
      e.target.value = "";
    }
  }

  async function createProject(e) {
    e.preventDefault();
    setError("");
    setCreating(true);
    try {
      const p = await api("/api/projects", {
        method: "POST",
        token,
        body: { title, description, structure },
      });
      setProjects((prev) => [p, ...prev]);
      setTitle("");
      setDescription("");
      setStructure(DEFAULT_SECTIONS);
      setExtractMsg("");
      setOpenId(p.id);
    } catch (e2) {
      setError(e2.message);
    } finally {
      setCreating(false);
    }
  }

  function logout() {
    localStorage.removeItem("pa_t");
    setToken("");
    setMe(null);
    setProjects([]);
  }

  if (!me) {
    return (
      <div className="page center">
        <div className="card narrow">
          <h1>Кабинет учителя</h1>
          <p className="muted small">Создай проект — получишь персональную ссылку для класса.</p>
          <div className="auth-tabs">
            <button className={`btn ${mode === "login" ? "" : "ghost"}`} onClick={() => setMode("login")}>Вход</button>
            <button className={`btn ${mode === "register" ? "" : "ghost"}`} onClick={() => setMode("register")}>Регистрация</button>
          </div>
          <form onSubmit={submit}>
            <label>Логин</label>
            <input value={login} onChange={(e) => setLogin(e.target.value)} placeholder="teacher" autoComplete="username" />
            <label>Пароль</label>
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="минимум 6 символов" autoComplete="current-password" />
            {error && <div className="err">{error}</div>}
            <button className="btn" disabled={busy} style={{ width: "100%", marginTop: 14 }}>
              {busy ? "Подожди…" : mode === "login" ? "Войти" : "Создать аккаунт"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  const open = projects.find((p) => p.id === openId);

  return (
    <div className="page">
      <div className="row between" style={{ marginBottom: 16 }}>
        <div>
          <h1>Привет, {me.login} 👋</h1>
          <span className="muted small">Учительский кабинет: проекты, прогресс, сводки</span>
        </div>
        <button className="btn ghost sm" onClick={logout}>Выйти</button>
      </div>

      {error && <div className="err">{error}</div>}

      {open ? (
        <ProjectView
          token={token}
          project={open}
          onBack={() => setOpenId(null)}
          attention={attention.filter((a) => a.project_id === open.id)}
        />
      ) : (
        <>
          <div className="card">
            <h3>Новый проект</h3>
            <form onSubmit={createProject} className="grid2">
              <div>
                <label>Название проекта *</label>
                <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Влияние соцсетей на подростков" required minLength={3} />
              </div>
              <div>
                <label>Описание / задание учителя</label>
                <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Что должен исследовать ученик" />
              </div>
              <div style={{ gridColumn: "1 / -1" }}>
                <label>Структура разделов черновика (по одному в строке)</label>
                <textarea
                  value={structure}
                  onChange={(e) => setStructure(e.target.value)}
                  rows={7}
                  placeholder={"Введение\nОсновная часть\nЗаключение\nСписок литературы"}
                />
                <div className="row" style={{ marginTop: 6, alignItems: "center", gap: 10 }}>
                  <label className="btn sm" style={{ marginBottom: 0, cursor: "pointer" }}>
                    {extracting ? "Извлекаю…" : "📄 Извлечь структуру из файла школы"}
                    <input type="file" accept=".pdf,.docx,.txt,.md" onChange={extractStructure} hidden />
                  </label>
                  <span className="small muted">Положение/методичка → ИИ выделит разделы → ты подтвердишь</span>
                </div>
                {extractMsg && (
                  <div className="small" style={{ color: "var(--green)", marginTop: 4 }}>{extractMsg}</div>
                )}
                <div className="small muted" style={{ marginTop: 4 }}>
                  Разделы станут полями черновика ученика — ровно как в положении твоей школы.
                  Оставь пустым — черновик будет обычным одним полем.
                </div>
              </div>
              <div className="row">
                <button className="btn" disabled={creating}>{creating ? "Создаю…" : "Создать проект"}</button>
                <span className="small muted">Ссылка для ученика появится сразу после создания</span>
              </div>
            </form>
          </div>

          <div className="card">
            <h3>Мои проекты ({projects.length})</h3>
            {!projects.length && <p className="muted">Проектов пока нет — создай первый выше.</p>}
            {projects.map((p) => (
              <div key={p.id} className="card project-card" style={{ marginTop: 10, padding: "12px 16px" }}>
                <div className="row between">
                  <div>
                    <b>{p.title}</b>
                    {(() => {
                      const n = attention.filter((a) => a.project_id === p.id).length;
                      return n ? (
                        <span
                          className="chip"
                          style={{ marginLeft: 8, background: "var(--orange-l)", color: "var(--orange)" }}
                          title="Ученики требуют внимания"
                        >
                          ⚠ {n}
                        </span>
                      ) : null;
                    })()}
                    <div className="small muted">создан {new Date(p.created_at).toLocaleDateString("ru-RU")}</div>
                  </div>
                  <div className="row">
                    <button className="btn sm" onClick={() => setOpenId(p.id)}>Открыть</button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
