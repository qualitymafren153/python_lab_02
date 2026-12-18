"""Прямые проверки парсеров, полей и регистрации форматов."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from streamstats import parsers
from streamstats.analysis import analyze_files
from streamstats.errors import (
    InvalidEventError,
    InvalidTimestampError,
    UnsupportedFormatError,
)
from streamstats.models import Event, parse_timestamp
from streamstats.parsers import (
    get_parser,
    line_parser,
    parse_csv,
    parse_jsonl,
    register_parser,
)


def test_csv_header_order_and_quoting() -> None:
    """Заголовок задаёт порядок полей, кавычки защищают запятые и переводы строк."""
    lines = [
        "source,message,timestamp,level,extra\r\n",
        'веб,"Ошибка, ""сеть""\n',
        'повтор",2026-10-20T13:02:00+03:00,ERROR,x\r\n',
    ]
    (event,) = parse_csv(lines)
    assert event == Event(
        datetime(2026, 10, 20, 10, 2, tzinfo=UTC),
        "ERROR",
        "веб",
        'Ошибка, "сеть"\nповтор',
    )


def test_csv_after_multiline_record() -> None:
    """Для ошибочной даты указать физическую строку начала записи."""
    lines = [
        "timestamp,level,source,message\n",
        '2026-10-20T10:00:00Z,INFO,api,"начало\n',
        'конец"\n',
        "2026-02-29T00:00:00Z,INFO,api,OK\n",
    ]
    events = parse_csv(lines)
    assert next(events).message == "начало\nконец"
    with pytest.raises(InvalidTimestampError, match="строка 4.*timestamp"):
        next(events)


@pytest.mark.parametrize(
    "header", ["timestamp,level,source", "message,level,source,timestamp,level"]
)
def test_invalid_csv_header(header: str) -> None:
    """В заголовке должны быть все обязательные поля без повторов."""
    with pytest.raises(InvalidEventError, match="строка 1"):
        next(parse_csv([header]))


def test_jsonl_unicode_and_escapes() -> None:
    """JSONL сохраняет Unicode и декодирует экранированный перевод строки."""
    line = (
        '{"timestamp":"2026-10-20T10:00:00Z","level":"INFO",'
        '"source":"сервер","message":"Привет, мир!\\n✓"}'
    )
    (event,) = parse_jsonl([line])
    assert event.source == "сервер"
    assert event.message == "Привет, мир!\n✓"
    assert event.timestamp == datetime(2026, 10, 20, 10, tzinfo=UTC)


@pytest.mark.parametrize("line", ["\n", "{", "[]", "false", '{"x":NaN}'])
def test_bad_jsonl(line: str) -> None:
    """Пустая строка, синтаксическая ошибка и значения вне схемы запрещены."""
    with pytest.raises(InvalidEventError, match="строка 1"):
        next(parse_jsonl([line]))


@pytest.mark.parametrize("field", ["timestamp", "level", "source", "message"])
def test_missing_field(field: str) -> None:
    """Пропуск обязательного поля диагностируется по его имени."""
    record = dict(
        timestamp="2026-09-01T10:00:00", level="DEBUG", source="api", message=""
    )
    del record[field]
    with pytest.raises(InvalidEventError, match=field):
        next(parse_jsonl([json.dumps(record)]))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("level", "NOTICE"),
        ("level", "info"),
        ("level", []),
        ("source", "  "),
        ("source", ""),
        ("source", 1),
        ("message", None),
        ("message", 2),
        ("message", "\ud800"),
    ],
)
def test_invalid_field(field: str, value: object) -> None:
    """Строго проверить типы, непустой источник и допустимые уровни."""
    data: dict[str, object] = {
        "timestamp": "2026-10-20T10:00:00",
        "level": "DEBUG",
        "source": "api",
        "message": "",
    }
    data[field] = value
    with pytest.raises(InvalidEventError, match=field):
        next(parse_jsonl([json.dumps(data)]))


@pytest.mark.parametrize(
    "bad",
    [None, 42, "2026-10-20", "2026-02-30T12:00", "не дата", "2026-10-20T12:00+01:99"],
)
def test_timestamp_error(bad: object) -> None:
    """Неверная временная метка имеет отдельный класс ошибки."""
    with pytest.raises(InvalidTimestampError, match="timestamp"):
        parse_timestamp(bad)


def test_lazy_parsers() -> None:
    """Для первого события не требуется доступ ко второй записи."""

    def lines(fmt: str) -> Iterator[str]:
        """Если потребитель забежит вперёд, тест сразу упадёт."""
        if fmt == "csv":
            yield "timestamp,level,source,message\n"
            yield "2026-10-20T10:00:00,INFO,api,\n"
        else:
            yield (
                '{"timestamp":"2026-10-20T10:00:00","level":"INFO",'
                '"source":"api","message":""}'
            )
        pytest.fail("Запрошена лишняя строка")

    assert next(parse_csv(lines("csv"))).message == ""
    assert next(parse_jsonl(lines("jsonl"))).message == ""


def test_plugin_registration(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Подключить новый парсер только на время теста, запретить замену имени."""
    monkeypatch.setattr(parsers, "_parsers", parsers._parsers.copy())

    def decode(line: str) -> Event:
        """Считать строку сообщением фиксированного источника."""
        return Event(
            parse_timestamp("2026-10-20T10:00:00"), "INFO", "test", line.strip()
        )

    parser = line_parser(decode)
    register_parser("plain", parser)
    path = tmp_path / "events.txt"
    path.write_text("одно\nдва\n", encoding="utf-8")
    assert analyze_files([path], "plain").by_source == {"test": 2}
    for name in ("plain", "csv", " "):
        with pytest.raises(ValueError):
            register_parser(name, parser)
    with pytest.raises(UnsupportedFormatError):
        get_parser("xml")
