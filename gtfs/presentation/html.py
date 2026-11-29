"""Кодирование данных для JSON-блока автономных HTML-страниц."""
import json


def embedded_json(payload):
    """Сериализует данные и экранирует начало HTML-тега внутри JSON."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
