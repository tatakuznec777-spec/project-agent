# -*- coding: utf-8 -*-
"""Парсинг загруженных источников: TXT, PDF, DOCX, PPTX."""
from __future__ import annotations

import io

SUPPORTED = ("txt", "md", "pdf", "docx", "pptx")


def extract_text(filename: str, data: bytes) -> str:
    """Возвращает текст файла. ValueError — формат не поддерживается/пусто."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if ext in ("txt", "md"):
        for enc in ("utf-8", "cp1251", "latin-1"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("Не удалось прочитать текстовый файл")

    elif ext == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)

    elif ext == "docx":
        import docx

        doc = docx.Document(io.BytesIO(data))
        text = "\n".join(p.text for p in doc.paragraphs)

    elif ext == "pptx":
        from pptx import Presentation

        prs = Presentation(io.BytesIO(data))
        parts = []
        for slide in prs.slides:
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    parts.append(shape.text)
        text = "\n".join(parts)

    else:
        raise ValueError(
            f"Формат .{ext or '?'} не поддерживается. Загрузи: {', '.join(SUPPORTED)}"
        )

    text = (text or "").strip()
    if not text:
        raise ValueError("Из файла не удалось извлечь текст (возможно, это скан — OCR будет позже)")
    return text
