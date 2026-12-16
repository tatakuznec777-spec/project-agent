import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { api, download } from "./api";

const STAGE_TITLES = {
  goal: "Цель и вопрос исследования",
  plan: "План и методы",
  sources: "Источники и материалы",
  draft: "Черновик работы",
  check: "Проверка логики",
  format: "Оформление и список литературы",
  defense: "Защита",
};

// Локальное вступление агента при входе на этап (без запроса к ИИ)
const STAGE_INTRO = {
  goal:
    "Этап «Цель и вопрос исследования»: расскажи, что хочешь выяснить, — я задам уточняющие вопросы. Цель напиши САМ, я проверю и помогу доработать. Готовое перенеси в «Черновик».",
  plan:
    "Этап «План и методы»: выбери метод (анкетирование, анализ публикаций, наблюдение) и наметь шаги исследования. Итоговый план зафиксируй в «Черновике».",
  sources:
    "Этап «Источники и материалы»: во вкладке «Источники» загрузи файлы (TXT, PDF, DOCX, PPTX). Из источников потом возьмём цифры и факты — что взял, записывай в «Черновик».",
  draft:
    "Этап «Черновик работы»: перенеси из чата цель, план, методы и первые выводы в поля «Черновика», нажми «Сохранить», затем «Проверить у агента».",
  check:
    "Этап «Проверка логики»: читай замечания справа, вноси правки в «Черновик» и проверяй повторно, пока все замечания не закроются. «Принято» — только после правки.",
  format:
    "Этап «Оформление и список литературы»: проверь ссылки на источники и оформление списка литературы в «Черновике» — по требованиям ГОСТ/ГОСТ Р 2.105.",
  defense:
    "Этап «Защита»: собери в «Черновике» тезисы выступления — цель, метод, находки, выводы. Проверь «Экспорт PDF» и готовь короткий рассказ: 3–5 минут.",
};

function JoinForm({ linkToken, onJoined }) {
  const [nickname, setNickname] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function join(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const r = await api("/api/join", { method: "POST", body: { token: linkToken, nickname } });
      localStorage.setItem("pa_s", r.student_token);
      onJoined(r.student_token, r);
    } catch (e2) {
      setError(e2.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page center">
      <div className="card narrow">
        <h1>Вход в проект</h1>
        <p className="muted small">
          Введи <b>имя и фамилию</b> (или имя с первой буквой фамилии) — чтобы двое с одинаковым
          именем не смешались. Без пароля. Уже работал над проектом? Введи <b>то же самое имя</b> —
          прогресс, черновик и чат вернутся.
        </p>
        <form onSubmit={join}>
          <label>Твоё имя (как к тебе обращается учитель)</label>
          <input value={nickname} onChange={(e) => setNickname(e.target.value)} placeholder="Саша Крылов или Саша К." required maxLength={64} />
          {error && <div className="err">{error}</div>}
          <button className="btn" disabled={busy} style={{ width: "100%", marginTop: 14 }}>
            {busy ? "Вхожу…" : "Войти в проект"}
          </button>
        </form>
      </div>
    </div>
  );
}

function Chat({ token, stage, name }) {
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [typing, setTyping] = useState(false);
  const [error, setError] = useState("");
  const scrollRef = useRef(null);

  async function load() {
    try {
      setMessages(await api("/api/student/messages", { token }));
    } catch (e) {
      setError(e.message);
    }
  }
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, typing]);

  async function send(e) {
    e.preventDefault();
    const msg = text.trim();
    if (!msg || typing) return;
    setError("");
    setText("");
    setTyping(true);
    try {
      await api("/api/student/chat", { method: "POST", token, body: { stage_key: stage, message: msg } });
      await load();
    } catch (e2) {
      setError(e2.message);
      setText(msg);
    } finally {
      setTyping(false);
    }
  }

  return (
    <div className="chat-box">
      <div className="chat-scroll" ref={scrollRef}>
        {!messages.length && (
          <div className="msg ai">
            Привет{name ? `, ${name}` : ""}! Я — агент сопровождения. Помогу с этапом «{STAGE_TITLES[stage]}»: задам вопросы и проверю текст, но писать за тебя не буду 🙂 Напиши, с чего начнём. Обсудили что-то важное — перенеси это во вкладку «Черновик»: из неё соберётся PDF.
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role === "user" ? "user" : "ai"}`}>{m.text}</div>
        ))}
        {!messages.some((m) => m.stage_key === stage && m.role === "ai") && (
          <div className="msg ai">{STAGE_INTRO[stage] || "Обсуди этап со мной: задам вопросы и проверю текст."}</div>
        )}
        {typing && <div className="typing">Агент печатает…</div>}
      </div>
      {error && <div className="err">{error}</div>}
      <form className="chat-input" onSubmit={send}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Сообщение агенту… (Enter — отправить)"
          maxLength={2000}
        />
        <button className="btn" disabled={typing}>Отправить</button>
      </form>
    </div>
  );
}

function Sources({ token }) {
  const [items, setItems] = useState([]);
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");

  async function load() {
    try {
      setItems(await api("/api/student/sources", { token }));
    } catch (e) {
      setError(e.message);
    }
  }
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function upload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError("");
    setOk("");
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api("/api/student/sources", { method: "POST", token, form: fd });
      setOk(`«${r.filename}» загружен: ${r.chars} симв. — агент может сверять утверждения с источником`);
      await load();
    } catch (e2) {
      setError(e2.message);
    }
    e.target.value = "";
  }

  return (
    <div>
      <div className="row between">
        <p className="muted small" style={{ margin: 0 }}>
          Форматы: TXT · MD · PDF · DOCX · PPTX — файл <b>до 10 МБ</b>.
          <br />
          Текст из файла обрезается до 30 000 знаков — этого хватает для проверки.
          <br />
          Агент опирается <b>только</b> на загруженные файлы: цитаты и цифры берутся оттуда.
        </p>
        <label className="btn orange file-btn">
          Загрузить файл
          <input type="file" accept=".txt,.md,.pdf,.docx,.pptx" onChange={upload} />
        </label>
      </div>
      {error && <div className="err">{error}</div>}
      {ok && <div className="ok">{ok}</div>}
      <div style={{ marginTop: 12 }}>
        {!items.length && <p className="muted small">Источников пока нет.</p>}
        {items.map((s) => (
          <div key={s.id} className="src-item">
            <span>📄 <b>{s.filename}</b></span>
            <span className="small muted">{s.chars} симв. · {new Date(s.created_at).toLocaleDateString("ru-RU")}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function Draft({ token }) {
  const [content, setContent] = useState("");
  const [version, setVersion] = useState(0);
  const [remarks, setRemarks] = useState([]);
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");
  const [checking, setChecking] = useState(false);
  const [saving, setSaving] = useState(false);

  async function load() {
    try {
      const d = await api("/api/student/draft", { token });
      setContent(d.content || "");
      setVersion(d.version || 0);
      setRemarks(await api("/api/student/remarks", { token }));
    } catch (e) {
      setError(e.message);
    }
  }
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function save() {
    setSaving(true);
    setError("");
    setOk("");
    try {
      const d = await api("/api/student/draft", { method: "POST", token, body: { content } });
      setVersion(d.version);
      setOk(`Сохранено (версия ${d.version})`);
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  }

  async function check() {
    setChecking(true);
    setError("");
    setOk("");
    try {
      const r = await api("/api/student/draft/check", { method: "POST", token });
      setRemarks((prev) => [...r.remarks, ...prev]);
      setOk(`Агент нашёл замечаний: ${r.remarks.length}`);
    } catch (e) {
      setError(e.message);
    } finally {
      setChecking(false);
    }
  }

  async function resolve(id) {
    try {
      await api(`/api/student/remarks/${id}/resolve`, { method: "POST", token });
      setRemarks((prev) => prev.map((r) => (r.id === id ? { ...r, resolved: 1 } : r)));
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <div className="grid2">
      <div>
        <div className="row between">
          <h3 style={{ margin: 0 }}>Черновик работы</h3>
          <span className="chip gray">версия {version}</span>
        </div>
        <div
          className="card"
          style={{ margin: "8px 0 0", padding: "10px 12px", background: "var(--orange-l)", borderColor: "#f3d5ad" }}
        >
          <b>Что делать:</b> 1️⃣ перенеси сюда из чата цель, план, методы и выводы → 2️⃣
          «Сохранить» → 3️⃣ «Проверить у агента» → 4️⃣ прочитай замечания справа и <b>внеси
          правки в текст</b> → 5️⃣ повтори проверку, пока замечания не закроются → 6️⃣ жми
          «Принято» <b>только после правки</b> — учитель видит, что принято. Именно этот текст
          уходит в PDF, чат — нет.
        </div>
        <textarea
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="Пиши цель, план, выводы здесь. Агент проверит логику и полноту — но текст твой."
          style={{ marginTop: 8, minHeight: 260 }}
          maxLength={100000}
        />
        <div
          className="muted small"
          style={{
            textAlign: "right",
            marginTop: 4,
            color: content.length > 95000 ? "var(--orange)" : undefined,
          }}
        >
          Символов: {content.length.toLocaleString("ru-RU")} / 100 000
          {content.length > 95000 ? " — скоро предел, сохрани главное" : ""}
        </div>
        <div className="row" style={{ marginTop: 8 }}>
          <button className="btn" onClick={save} disabled={saving}>{saving ? "Сохраняю…" : "Сохранить"}</button>
          <button className="btn orange" onClick={check} disabled={checking}>
            {checking ? "Агент проверяет…" : "Проверить у агента"}
          </button>
        </div>
        {error && <div className="err">{error}</div>}
        {ok && <div className="ok">{ok}</div>}
      </div>
      <div>
        <h3>Замечания агента</h3>
        {!remarks.length && <p className="muted small">Напиши черновик и нажми «Проверить у агента» — здесь появятся замечания по логике, полноте и оформлению.</p>}
        {remarks.map((r) => (
          <div key={r.id} className={`remark ${r.resolved ? "resolved" : ""}`}>
            <span className="remark-text">{r.text}</span>
            {!r.resolved ? (
              <button className="btn green sm" onClick={() => resolve(r.id)}>Принято</button>
            ) : (
              <span className="chip green">✓</span>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export default function Student() {
  const { token: linkToken } = useParams();
  const [stoken, setStoken] = useState(() => {
    // ?fresh=1 — «войти другим» (кнопка учителя): чистим память браузера, покажем форму входа
    if (new URLSearchParams(window.location.search).get("fresh") === "1") {
      localStorage.removeItem("pa_s");
    }
    return localStorage.getItem("pa_s") || "";
  });
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState("chat");
  const [stage, setStage] = useState("goal");

  async function load(token) {
    try {
      const d = await api("/api/student/project", { token });
      // Сохранённый ученик — из ДРУГОГО проекта? Ссылка чужая → чистим память и показываем вход
      if (linkToken && d.project?.token && d.project.token !== linkToken) {
        localStorage.removeItem("pa_s");
        setStoken("");
        setData(null);
        return;
      }
      setData(d);
      const first = (d.stages || []).find((s) => s.status !== "done");
      if (first) setStage(first.key);
    } catch (e) {
      localStorage.removeItem("pa_s");
      setStoken("");
      setData(null);
      setError("");
    }
  }
  useEffect(() => {
    if (stoken) load(stoken);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stoken]);

  async function setStageStatus(key, status) {
    try {
      await api("/api/student/stage", { method: "POST", token: stoken, body: { stage_key: key, status } });
      await load(stoken);
    } catch (e) {
      setError(e.message);
    }
  }

  async function exportPdf() {
    try {
      await download("/api/student/export/pdf", stoken, "проект.pdf");
    } catch (e) {
      setError(e.message);
    }
  }

  if (!stoken) {
    return <JoinForm linkToken={linkToken} onJoined={(t) => setStoken(t)} />;
  }
  if (!data) {
    return (
      <div className="page center">
        <div className="card narrow"><p className="muted">{error || "Загружаю проект…"}</p></div>
      </div>
    );
  }

  const { project, stages, quotas, nickname } = data;
  const doneCount = stages.filter((s) => s.status === "done").length;
  const selected = stages.find((s) => s.key === stage) || stages[0];

  return (
    <div className="page">
      <div className="hero">
        <div className="row between">
          <div>
            <h1 style={{ marginBottom: 4 }}>{project.title}</h1>
            <p>Участник: <b>{nickname}</b> · этап-контекст чата: <b>{STAGE_TITLES[stage]}</b></p>
          </div>
          <div className="row">
            <span className="chip green">Готово {doneCount}/7</span>
            <button
              className="btn ghost sm"
              title="Выйти и войти другим именем — чат будет пустым"
              onClick={() => {
                localStorage.removeItem("pa_s");
                setStoken("");
                setData(null);
              }}
            >
              Сменить участника
            </button>
            <button className="btn orange" onClick={exportPdf}>⬇ Экспорт PDF</button>
          </div>
        </div>
        <div className="stages-done-bar"><div style={{ width: `${(doneCount / 7) * 100}%` }} /></div>
      </div>

      {error && <div className="err">{error}</div>}

      <div
        className="card"
        style={{ marginBottom: 14, background: "var(--orange-l)", borderColor: "#f3d5ad" }}
      >
        <b>📖 Как работать:</b> 1️⃣ обсуди этап в чате с агентом →{" "}
        2️⃣ перенеси главное (цель, план, методы, выводы) во вкладку{" "}
        <b>«Черновик»</b> → 3️⃣ нажми <b>«Проверить у агента»</b> и закрой замечания →{" "}
        4️⃣ отметь этап <b>«готово»</b> → 5️⃣ кнопка <b>«Экспорт PDF»</b> соберёт черновик,
        замечания и источники в один файл. <b>Чат в PDF не попадает — всё важное фиксируй в
        черновике!</b>
      </div>

      <div className="student-layout">
        <div className="card">
          <h3>Чеклист проекта</h3>
          {stages.map((s, i) => (
            <div
              key={s.key}
              className={`stage ${s.status} ${s.key === stage ? "selected" : ""}`}
              onClick={() => setStage(s.key)}
            >
              <span className="stage-num">{s.status === "done" ? "✓" : i + 1}</span>
              <span>{s.title}</span>
              <span className="stage-status">
                {s.status === "done" ? "готово" : s.status === "in_progress" ? "в работе" : ""}
              </span>
            </div>
          ))}
          <div className="row" style={{ marginTop: 12 }}>
            <button
              className="btn ghost sm"
              onClick={() => setStageStatus(stage, selected.status === "in_progress" ? "not_started" : "in_progress")}
            >
              {selected.status === "in_progress" ? "Снять «в работе»" : "В работу"}
            </button>
            <button
              className={`btn sm ${selected.status === "done" ? "ghost" : "green"}`}
              onClick={() => setStageStatus(stage, selected.status === "done" ? "in_progress" : "done")}
            >
              {selected.status === "done" ? "Отменить ✓" : "Отметить готово"}
            </button>
          </div>
          <div className="quota-bar">
            <span className="chip gray" title="Остаток запросов в минуту">ИИ: {quotas.per_min_left}/мин</span>
            <span className="chip gray" title="Остаток запросов за день">за день: {quotas.per_day_left}</span>
          </div>
        </div>

        <div className="card">
          <div className="tabs">
            <button className={`tab ${tab === "chat" ? "active" : ""}`} onClick={() => setTab("chat")}>💬 Чат с агентом</button>
            <button className={`tab ${tab === "sources" ? "active" : ""}`} onClick={() => setTab("sources")}>📚 Источники</button>
            <button className={`tab ${tab === "draft" ? "active" : ""}`} onClick={() => setTab("draft")}>📝 Черновик и проверка</button>
          </div>
          {tab === "chat" && <Chat token={stoken} stage={stage} name={data ? data.nickname : ""} />}
          {tab === "sources" && <Sources token={stoken} />}
          {tab === "draft" && <Draft token={stoken} />}
        </div>
      </div>
    </div>
  );
}
