# -*- coding: utf-8 -*-
"""Офлайн-проверка llm.chat без сети и без ключа: подменяем OAuth/models/chat.

Прогоняет реальный путь кода: OAuth → 404 по несуществующей модели → fallback на
модель из списка ключа → кэширование рабочей модели → повторный вызов.
Ловит ошибки области видимости (UnboundLocalError и т.п.), которые НЕ видны
в demo-режиме и при фейковом ключе.
Запуск: python check_llm_offline.py
"""
from unittest.mock import MagicMock, patch

from app import config, llm

config.GIGACHAT_AUTH_KEY = "offline-test-key"  # иначе уйдём в demo-режим


def fake_post(url, **kw):
    r = MagicMock()
    if "oauth" in url:
        r.status_code = 200
        r.json.return_value = {"access_token": "TOK", "expires_at": 9999999999999}
    elif "chat/completions" in url:
        model = kw["json"]["model"]
        if model == "GigaChat-2":
            r.status_code = 200
            r.text = '{"ok":true}'
            r.json.return_value = {
                "choices": [
                    {"message": {"content": "Цель: выяснить влияние соцсетей на подростков."}}
                ],
                "usage": {"total_tokens": 42},
            }
        else:
            # имитируем ответ сервера на несуществующую у этого ключа модель
            r.status_code = 404
            r.text = '{"status":404,"message":"No such model"}'
    else:
        r.status_code = 500
        r.text = "unexpected url: " + str(url)
    return r


def fake_get(url, **kw):
    r = MagicMock()
    r.status_code = 200
    r.json.return_value = {"data": [{"id": "GigaChat-2"}, {"id": "GigaChat-2-Max"}]}
    return r


with patch.object(llm.requests, "post", side_effect=fake_post), patch.object(
    llm.requests, "get", side_effect=fake_get
):
    reply, tokens = llm.chat([{"role": "user", "text": "помоги"}], context="этап: цель")
    assert "Цель" in reply, f"неожиданный ответ: {reply!r}"
    assert tokens == 42, tokens
    assert llm._active_model == "GigaChat-2", f"не закэшировалась модель: {llm._active_model}"
    # повторный вызов — рабочая модель должна использоваться сразу (кэш)
    reply2, _ = llm.chat([{"role": "user", "text": "и ещё"}], context="ctx")
    assert "Цель" in reply2, reply2

print("OK: fallback по 404, кэш рабочей модели и повторный вызов — работают")
