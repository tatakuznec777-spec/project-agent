# -*- coding: utf-8 -*-
"""Экспорт проекта в PDF: этапы, черновик, замечания, библиография.

fpdf2 + шрифт DejaVuSans (кириллица) из папки fonts/ — работает локально на любой ОС.
"""
import re
from datetime import datetime
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos

FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"

TEAL_D = (0, 78, 107)
INK = (30, 43, 51)
GRAY = (94, 110, 122)
GREEN = (30, 163, 107)
ORANGE = (181, 106, 10)

_STATUS = {
    "done": (GREEN, "✓ Готово"),
    "in_progress": (ORANGE, "• в работе"),
    "not_started": (GRAY, "— не начат"),
}


class _PDF(FPDF):
    project_title = ""

    def footer(self):  # noqa: D102 — переопределение колбэка fpdf
        self.set_y(-14)
        self.set_font("DejaVu", size=8)
        self.set_text_color(140, 140, 140)
        title = self.project_title[:48]
        self.cell(0, 10, f"«ПроГи» · агент сопровождения проектной работы · {title} · стр. {self.page_no()}",
                  align="C")


def _mc(pdf: _PDF, h: float, text: str, *, font_style: str = "", size: float = 10.5,
        color: tuple = INK, fill: bool = False) -> None:
    """multi_cell + гарантированный возврат курсора в левое поле."""
    pdf.set_font("DejaVu", font_style, size)
    pdf.set_text_color(*color)
    pdf.multi_cell(0, h, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT, fill=fill)


def _section(pdf: _PDF, title: str) -> None:
    pdf.ln(4)
    pdf.set_fill_color(217, 240, 247)
    _mc(pdf, 8, title, font_style="B", size=12, color=TEAL_D, fill=True)


def build_project_pdf(
    *,
    project_title: str,
    nickname: str,
    stages: list[dict],
    draft_text: str,
    remarks: list[dict],
    sources: list[dict],
) -> bytes:
    """Собирает PDF проекта и возвращает байты."""
    pdf = _PDF(format="A4")
    pdf.project_title = (project_title or "Проект").replace("\n", " ").strip()[:60]
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_font("DejaVu", "", str(FONTS_DIR / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONTS_DIR / "DejaVuSans-Bold.ttf"))
    pdf.add_page()

    # --- шапка ---
    _mc(pdf, 8, "Проект учащегося", font_style="B", size=15, color=TEAL_D)
    _mc(
        pdf,
        5.5,
        f"Проект: {project_title}\n"
        f"Учащийся: {nickname}\n"
        f"Дата экспорта: {datetime.now():%d.%m.%Y %H:%M}",
    )

    # --- этапы ---
    _section(pdf, "Этапы проекта")
    for st in stages:
        color, label = _STATUS.get(st.get("status", "not_started"), (GRAY, "— не начат"))
        _mc(pdf, 6, f"{label}   {st.get('title', st.get('key', ''))}",
            font_style="B", color=color)

    # --- черновик ---
    _section(pdf, "Черновик работы")
    text = (draft_text or "").strip()
    _mc(pdf, 5.5, text if text else "(черновик пока пуст — ученик работает над текстом)")

    # --- замечания ---
    _section(pdf, "Замечания агента")
    if remarks:
        for i, r in enumerate(remarks, 1):
            mark = "✓ " if r.get("resolved") else ""
            # убираем нумерацию модели — своя скобочная нумерация в PDF
            clean = re.sub(r"^\s*\d+[.)]\s*", "", str(r.get("text", "")))
            _mc(pdf, 5.5, f"{i}. {mark}{clean}")
    else:
        _mc(pdf, 5.5, "Замечаний нет — черновик не проверялся или правки приняты.")

    # --- библиография ---
    _section(pdf, "Список источников (библиография)")
    if sources:
        for i, s in enumerate(sources, 1):
            name = str(s.get("filename", "файл")).strip()
            date = s.get("created_at")
            date_str = date.strftime("%d.%m.%Y") if hasattr(date, "strftime") else str(date or "")
            _mc(pdf, 5.5, f"{i}. {name}. — файл, добавлен {date_str}.")
    else:
        _mc(pdf, 5.5, "Источники не загружены — добавь файлы на этапе «Источники».")

    pdf.ln(6)
    _mc(
        pdf,
        5,
        "Документ сгенерирован сервисом «Агент сопровождения проектной работы»: "
        "ИИ помогал сопровождать проект, но не писал текст за ученика.",
        size=8.5,
        color=GRAY,
    )
    return bytes(pdf.output())
