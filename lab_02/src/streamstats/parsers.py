"""Потоковые парсеры. Файл открывает и закрывает вызывающая сторона."""

import csv
import json
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from typing import Never

from .constants import EVENT_FIELDS
from .errors import InvalidEventError, UnsupportedFormatError
from .models import Event

type ErrorHandler = Callable[[int, InvalidEventError], None]
type Parser = Callable[[Iterable[str], ErrorHandler], Iterator[Event]]


def _fail(line: int, error: InvalidEventError) -> Never:
    """Без обработчика остановиться на первой ошибке, сохранив её тип."""
    raise type(error)(f"строка {line}: {error}") from error


def _invalid_constant(value: str) -> Never:
    """Отклонить NaN и бесконечности, которые json.loads обычно допускает."""
    raise InvalidEventError(f"Недопустимое значение JSON: {value}")


def _json_event(line: str) -> Event:
    """Прочитать ровно один объект JSON."""
    try:
        data = json.loads(line, parse_constant=_invalid_constant)
    except json.JSONDecodeError as error:
        raise InvalidEventError(f"Неверный JSON, позиция {error.pos + 1}") from error
    except (ValueError, RecursionError) as error:
        raise InvalidEventError(f"Неверный JSON: {error}") from error
    if not isinstance(data, dict):
        raise InvalidEventError("Ожидается объект JSON")
    return Event.from_mapping(data)


def _pipe_event(line: str) -> Event:
    """Разделить запись по первым трём вертикальным чертам."""
    parts = line.rstrip("\r\n").split("|", maxsplit=3)
    if len(parts) != len(EVENT_FIELDS):
        raise InvalidEventError("Ожидаются четыре поля через |")
    return Event.from_mapping(dict(zip(EVENT_FIELDS, parts, strict=True)))


def line_parser(decode: Callable[[str], Event]) -> Parser:
    """Превратить функцию разбора одной строки в потоковый парсер."""

    def parse(lines: Iterable[str], on_error: ErrorHandler) -> Iterator[Event]:
        """Передать номер повреждённой строки обработчику и продолжить, если можно."""
        for number, line in enumerate(lines, start=1):
            try:
                event = decode(line)
            except InvalidEventError as error:
                on_error(number, error)
            else:
                yield event

    return parse


def parse_jsonl(
    lines: Iterable[str], on_error: ErrorHandler = _fail
) -> Iterator[Event]:
    """Читать JSONL по одному объекту на физическую строку."""
    return line_parser(_json_event)(lines, on_error)


def _csv_rows(
    lines: Iterable[str], on_error: ErrorHandler
) -> Iterator[tuple[int, list[str]]]:
    """Помнить физические строки только текущей CSV-записи для восстановления."""
    remaining = iter(lines)
    replay: deque[str] = deque()
    current: list[str] = []

    def source() -> Iterator[str]:
        """Сначала вернуть строки, ошибочно захваченные незакрытой кавычкой."""
        while True:
            line = replay.popleft() if replay else next(remaining, None)
            if line is None:
                return
            current.append(line)
            yield line

    reader = csv.reader(source(), strict=True)
    start = 1
    while True:
        current.clear()
        try:
            row = next(reader)
        except StopIteration:
            return
        except csv.Error as error:
            if start == 1:
                raise InvalidEventError(
                    f"строка 1: ошибка заголовка CSV: {error}"
                ) from error
            on_error(start, InvalidEventError(f"Неверный CSV: {error}"))
            # В режиме пропуска отбрасываем лишь начало испорченной записи.
            replay.extendleft(reversed(current[1:]))
            reader = csv.reader(source(), strict=True)
            start += 1
        else:
            yield start, row
            start += len(current)


def parse_csv(lines: Iterable[str], on_error: ErrorHandler = _fail) -> Iterator[Event]:
    """Сопоставить колонки с именами из заголовка в произвольном порядке."""
    rows = _csv_rows(lines, on_error)
    first = next(rows, None)
    if first is None:
        return
    _, header = first
    missing = [key for key in EVENT_FIELDS if key not in header]
    if missing:
        raise InvalidEventError(f"строка 1: в CSV нет полей {', '.join(missing)}")
    if len(set(header)) != len(header):
        raise InvalidEventError("строка 1: повторяющиеся имена столбцов CSV")

    for start, row in rows:
        try:
            if len(row) != len(header):
                raise InvalidEventError(
                    f"В CSV ожидается {len(header)} полей, получено {len(row)}"
                )
            event = Event.from_mapping(dict(zip(header, row, strict=True)))
        except InvalidEventError as error:
            on_error(start, error)
        else:
            yield event


_parsers: dict[str, Parser] = {}


def register_parser(name: str, parser: Parser) -> None:
    """Зарегистрировать новый формат без перезаписи существующего."""
    if not name.strip() or name in _parsers:
        raise ValueError(f"Пустое или занятое имя формата: {name!r}")
    _parsers[name] = parser


def get_parser(name: str) -> Parser:
    """Найти парсер до открытия входного файла."""
    if name not in _parsers:
        raise UnsupportedFormatError(
            f"Неизвестный формат {name!r}. Доступны {', '.join(_parsers)}"
        )
    return _parsers[name]


register_parser("csv", parse_csv)
register_parser("jsonl", parse_jsonl)
register_parser("pipe", line_parser(_pipe_event))
