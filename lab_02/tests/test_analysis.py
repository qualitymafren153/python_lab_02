"""Проверка общей статистики, фильтрации и режимов ошибок."""

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from streamstats.analysis import EventFilter, Statistics, analyze_files
from streamstats.errors import InvalidEventError, InvalidTimestampError
from streamstats.models import Event, parse_timestamp
from streamstats.report import build_report


@pytest.mark.parametrize(
    ("name", "content"),
    [("jsonl", ""), ("csv", ""), ("csv", "timestamp,level,source,message\n")],
)
def test_empty_file(tmp_path: Path, name: str, content: str) -> None:
    """Пустой вход даёт полный набор полей с нулями и пустыми границами."""
    path = tmp_path / "empty"
    path.write_text(content, encoding="utf-8")
    assert build_report(analyze_files([path], name)) == {
        "total": 0,
        "by_level": {"DEBUG": 0, "INFO": 0, "WARNING": 0, "ERROR": 0, "CRITICAL": 0},
        "by_source": {},
        "top_error_sources": [],
        "first_timestamp": None,
        "last_timestamp": None,
        "skipped_invalid": 0,
    }


def test_equivalent_input_formats() -> None:
    """Разные способы записи одной выборки дают одинаковую статистику."""
    examples = Path(__file__).resolve().parents[1] / "examples"
    csv_stats = analyze_files([examples / "events.csv"], "csv")
    assert csv_stats == analyze_files([examples / "events.jsonl"], "jsonl")
    assert csv_stats == analyze_files([examples / "events.pipe"], "pipe")
    assert csv_stats.total == 7
    assert csv_stats.by_source == {"api": 2, "веб": 3, "база": 2}
    assert csv_stats.top_sources() == [("база", 2), ("api", 1), ("веб", 1)]


def test_multiple_files_and_timezones(tmp_path: Path) -> None:
    """Каждый файл имеет заголовок, границы сравниваются по времени в UTC."""
    header = "timestamp,level,source,message\n"
    first, second = tmp_path / "a.csv", tmp_path / "b.csv"
    first.write_text(
        header + "2026-10-20T09:00:00-03:00,CRITICAL,БД,Полный диск\n"
        "2026-10-20T10:00:00Z,INFO,api,OK\n",
        encoding="utf-8-sig",
    )
    second.write_text(
        header + "2026-10-20T11:00:00+03:00,ERROR,БД,Сбой\n"
        "2026-10-20T10:15:00,WARNING,api,Повтор\n",
        encoding="utf-8",
    )
    stats = analyze_files([first, second], "csv")
    assert stats == analyze_files([second, first], "csv")
    assert build_report(stats) == {
        "total": 4,
        "by_level": {"DEBUG": 0, "INFO": 1, "WARNING": 1, "ERROR": 1, "CRITICAL": 1},
        "by_source": {"БД": 2, "api": 2},
        "top_error_sources": [{"source": "БД", "count": 2}],
        "first_timestamp": "2026-10-20T08:00:00Z",
        "last_timestamp": "2026-10-20T12:00:00Z",
        "skipped_invalid": 0,
    }


@pytest.mark.parametrize("names", ["gfedcba", "abcdefg"])
def test_top_five_ties_and_limit(names: str) -> None:
    """На границе top-5 равенство решается именем независимо от порядка."""
    stats = Statistics()
    moment = parse_timestamp("2026-10-20T10:00:00Z")
    for name in names:
        stats.add(Event(moment, "ERROR", name, ""))
    stats.add(Event(moment, "CRITICAL", "g", ""))
    stats.add(Event(moment, "WARNING", "a", ""))
    assert stats.top_sources() == [("g", 2), ("a", 1), ("b", 1), ("c", 1), ("d", 1)]
    assert stats.top_sources(2) == [("g", 2), ("a", 1)]
    assert len(stats.top_sources(10)) == 7


@pytest.mark.parametrize(
    "bad",
    [
        "\n",
        "2026-10-20T10:00:00Z,INFO,api\n",
        "2026-10-20T10:00:00Z,INFO,api,msg,extra\n",
        '2026-10-20T10:00:00Z,INFO,api,"unclosed\n',
        "2026-10-20T10:00:00Z,INVALID,api,msg\n",
    ],
)
def test_bad_csv_row(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, bad: str
) -> None:
    """Повреждение видно в обоих режимах, следующая строка восстанавливается."""
    path = tmp_path / "input.csv"
    data = (
        "timestamp,level,source,message\n"
        "2026-10-20T09:00:00Z,DEBUG,api,OK\n"
        + bad
        + "2026-10-20T11:00:00Z,ERROR,db,timeout\n"
    )
    path.write_text(data, encoding="utf-8")
    with pytest.raises(InvalidEventError, match="Файл 1.*input.csv.*строка 3"):
        analyze_files([path], "csv")
    assert not caplog.records
    stats = analyze_files([path], "csv", skip_invalid=True)
    assert stats.by_source == {"api": 1, "db": 1}
    assert stats.skipped_invalid == 1
    (warning,) = caplog.records
    assert warning.levelno == logging.WARNING
    assert "строка 3" in warning.getMessage()
    assert path.read_text(encoding="utf-8") == data


def test_bad_date_stops_before_next_file(tmp_path: Path) -> None:
    """После первой ошибки анализатор даже не запрашивает второй путь."""

    def paths() -> Iterator[Path]:
        """Попытка читать второй файл нарушает строгий режим."""
        path = tmp_path / "log.jsonl"
        path.write_text('{"timestamp":"вчера"}\n', encoding="utf-8")
        yield path
        pytest.fail("Запрошен следующий файл")

    with pytest.raises(InvalidTimestampError, match="Файл 1.*строка 1.*timestamp"):
        analyze_files(paths(), "jsonl")


def test_skips_counted_before_filter(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Два предупреждения для плохих строк, отфильтрованное событие исправно."""
    path = tmp_path / "sample.pipe"
    path.write_bytes(
        b"2026-10-20T09:00:00Z|ERROR|api|\xff\n"
        b"bad\n"
        b"2026-10-20T09:00:00Z|INFO|api|OK\n"
        b"2026-10-20T10:00:00Z|ERROR|api|part|two\n"
    )
    stats = analyze_files(
        [path], "pipe", skip_invalid=True, filters=EventFilter(level="ERROR")
    )
    assert stats.total == 1
    assert stats.skipped_invalid == 2
    assert len(caplog.records) == 2
    assert "строка 1" in caplog.records[0].getMessage()
    assert "строка 2" in caplog.records[1].getMessage()


def test_filter_is_lazy() -> None:
    """Фильтр не считывает весь вход перед выдачей первого совпадения."""

    def events() -> Iterator[Event]:
        """Остановиться на первой подходящей записи."""
        moment = parse_timestamp("2026-10-20T10:00:00")
        yield Event(moment, "INFO", "api", "OK")
        yield Event(moment, "ERROR", "api", "Сбой")
        pytest.fail("Запрошена запись после совпадения")

    selected = EventFilter(level="ERROR", source="api").select(events())
    assert next(selected).message == "Сбой"
