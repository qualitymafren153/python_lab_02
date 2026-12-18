"""Ленивая фильтрация и накопление статистики за один проход."""

import logging
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from heapq import nsmallest
from pathlib import Path

from .constants import DEFAULT_TOP, ERROR_LEVELS, LEVELS
from .errors import InvalidEventError
from .models import Event
from .parsers import Parser, get_parser

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EventFilter:
    """Все заданные условия применяются одновременно, границы включены."""

    since: datetime | None = None
    until: datetime | None = None
    level: str | None = None
    source: str | None = None

    def select(self, events: Iterable[Event]) -> Iterator[Event]:
        """Запрашивать следующее событие только по мере обхода результата."""
        for event in events:
            if self.since is not None and event.timestamp < self.since:
                continue
            if self.until is not None and event.timestamp > self.until:
                continue
            if self.level is not None and event.level != self.level:
                continue
            if self.source is not None and event.source != self.source:
                continue
            yield event


@dataclass(slots=True)
class Statistics:
    """Счётчики и границы времени для всех переданных файлов вместе."""

    total: int = 0
    by_level: Counter[str] = field(
        default_factory=lambda: Counter(dict.fromkeys(LEVELS, 0))
    )
    by_source: Counter[str] = field(default_factory=Counter)
    errors_by_source: Counter[str] = field(default_factory=Counter)
    first_timestamp: datetime | None = None
    last_timestamp: datetime | None = None
    skipped_invalid: int = 0

    def add(self, event: Event) -> None:
        """Обновить статистику без сохранения события."""
        self.total += 1
        self.by_level[event.level] += 1
        self.by_source[event.source] += 1
        if event.level in ERROR_LEVELS:
            self.errors_by_source[event.source] += 1
        if self.first_timestamp is None or event.timestamp < self.first_timestamp:
            self.first_timestamp = event.timestamp
        if self.last_timestamp is None or event.timestamp > self.last_timestamp:
            self.last_timestamp = event.timestamp

    def top_sources(self, limit: int = DEFAULT_TOP) -> list[tuple[str, int]]:
        """Выбрать источники по убыванию числа ошибок, затем по имени."""
        return nsmallest(
            limit, self.errors_by_source.items(), key=lambda item: (-item[1], item[0])
        )


def _analyze_file(
    path: Path,
    number: int,
    parser: Parser,
    stats: Statistics,
    filters: EventFilter,
    skip_invalid: bool,
) -> None:
    """Ограничить время жизни файла одним проходом парсера."""
    label = f"Файл {number} ({path})"

    def handle_invalid(line: int, error: InvalidEventError) -> None:
        """Остановить анализ или учесть пропуск одной испорченной записи."""
        if not skip_invalid:
            raise type(error)(f"строка {line}: {error}") from error
        logger.warning("%s, строка %d: %s", label, line, error)
        stats.skipped_invalid += 1

    try:
        with path.open(
            encoding="utf-8-sig", errors="surrogateescape", newline=""
        ) as file:
            events = parser(file, handle_invalid)
            for event in filters.select(events):
                stats.add(event)
    except InvalidEventError as error:
        raise type(error)(f"{label}, {error}") from error
    except OSError as error:
        raise OSError(f"{label}: {error}") from error


def analyze_files(
    paths: Iterable[Path],
    input_format: str,
    *,
    skip_invalid: bool = False,
    filters: EventFilter | None = None,
) -> Statistics:
    """Последовательно обработать файлы одним парсером и объединить счётчики."""
    parser = get_parser(input_format)
    stats = Statistics()
    selection = filters or EventFilter()
    for number, path in enumerate(paths, start=1):
        _analyze_file(path, number, parser, stats, selection, skip_invalid)
    return stats
