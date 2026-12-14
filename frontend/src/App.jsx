import { BrowserRouter, Route, Routes, Link } from "react-router-dom";
import Teacher from "./Teacher";
import Student from "./Student";

function NotFound() {
  return (
    <div className="page center">
      <div className="card narrow">
        <h2>Страница не найдена</h2>
        <p className="muted">Проверь ссылку. Ученики входят по ссылке вида <code>/p/токен</code>.</p>
        <Link className="btn" to="/">На главную</Link>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <div className="topbar">
        <Link to="/" className="brand">
          <span className="brand-dot" />
          ПроГи - агент сопровождения проектной работы
        </Link>
        <span className="topbar-tag">хакатон «ИИ для образования»</span>
      </div>
      <Routes>
        <Route path="/" element={<Teacher />} />
        <Route path="/p/:token" element={<Student />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </BrowserRouter>
  );
}
