"""Проверка полей, общая для всех входных форматов."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from .constants import ISO_TIMESTAMP, LEVELS
from .errors import InvalidEventError, InvalidTimestampError


def parse_timestamp(value: object) -> datetime:
    """Привести дату со временем к UTC. Без смещения считаем время UTC."""
    if not isinstance(value, str) or not ISO_TIMESTAMP.fullmatch(value):
        raise InvalidTimestampError("timestamp: нужны дата и время ISO 8601")
    try:
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is None:
            return moment.replace(tzinfo=UTC)
        return moment.astimezone(UTC)
    except (ValueError, OverflowError) as error:
        raise InvalidTimestampError(f"timestamp: неверная дата {value!r}") from error


def _text(data: Mapping[str, object], key: str) -> str:
    """Извлечь строку, различая отсутствие поля и пустое значение."""
    if key not in data:
        raise InvalidEventError(f"Отсутствует поле {key}")
    value = data[key]
    if not isinstance(value, str):
        raise InvalidEventError(f"{key}: ожидается строка")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise InvalidEventError(f"{key}: некорректный Unicode") from error
    return value


@dataclass(frozen=True, slots=True)
class Event:
    """Одна запись журнала с временной меткой в UTC."""

    timestamp: datetime
    level: str
    source: str
    message: str

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> "Event":
        """Проверить поля записи и создать событие."""
        timestamp = parse_timestamp(data.get("timestamp"))
        level = _text(data, "level")
        if level not in LEVELS:
            raise InvalidEventError(f"level: неизвестный уровень {level!r}")
        source = _text(data, "source")
        if not source.strip():
            raise InvalidEventError("source: ожидается непустая строка")
        return cls(timestamp, level, source, _text(data, "message"))
