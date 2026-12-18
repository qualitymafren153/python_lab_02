"""Общий контракт события и настройки анализа."""

import re
from struct import Struct

EVENT_FIELDS = ("timestamp", "level", "source", "message")
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
ERROR_LEVELS = frozenset({"ERROR", "CRITICAL"})
DEFAULT_TOP = 5

# fromisoformat сам нормализует +01:99. Минуты пояса проверяем до разбора.
ISO_TIMESTAMP = re.compile(
    r"\d{4}-?\d{2}-?\d{2}[Tt ]"
    r"\d{2}(?::?\d{2}(?::?\d{2}(?:[.,]\d+)?)?)?"
    r"(?:Z|[+-]\d{2}(?::?[0-5]\d)?)?"
)

BINARY_HEADER = Struct(">BBHI")  # Длины четырёх полей в байтах.
MAX_RECORD_BYTES = 1 << 20  # 1 МиБ данных на бинарное событие.
POLL_INTERVAL = 0.1  # Секунды между проверками конца файла.
