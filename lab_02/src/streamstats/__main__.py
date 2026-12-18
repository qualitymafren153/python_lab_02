"""Командный интерфейс потокового анализатора."""

import argparse
import logging
import sys
from pathlib import Path

from .analysis import EventFilter, analyze_files
from .constants import DEFAULT_TOP, LEVELS
from .errors import CLIConfigError, InvalidTimestampError, StreamStatsError
from .models import parse_timestamp
from .report import write_report


def build_parser() -> argparse.ArgumentParser:
    """Описать команду analyze и её параметры."""
    parser = argparse.ArgumentParser(
        prog="python -m streamstats",
        description="Потоковый анализ журналов событий CSV и JSONL",
        epilog="Параметры анализа: python -m streamstats analyze --help",
    )
    commands = parser.add_subparsers(dest="command", required=True, title="Команды")
    analyze = commands.add_parser(
        "analyze", help="собрать общий отчёт по файлам", allow_abbrev=False
    )
    analyze.add_argument("inputs", metavar="INPUT", type=Path, nargs="+")
    analyze.add_argument(
        "--format", required=True, metavar="FORMAT", help="csv, jsonl или pipe"
    )
    analyze.add_argument(
        "--output", type=Path, metavar="REPORT", help="по умолчанию stdout"
    )
    analyze.add_argument(
        "--skip-invalid", action="store_true", help="пропускать ошибки с WARNING"
    )
    analyze.add_argument("--report-format", choices=("json", "csv"), default="json")
    analyze.add_argument(
        "--top", type=int, default=DEFAULT_TOP, metavar="N", help="размер рейтинга"
    )
    filters = analyze.add_argument_group("Фильтры событий")
    filters.add_argument("--since", metavar="ISO", help="начало интервала включительно")
    filters.add_argument("--until", metavar="ISO", help="конец интервала включительно")
    filters.add_argument("--level", choices=LEVELS)
    filters.add_argument("--source", help="точное имя источника")
    return parser


def _validate(args: argparse.Namespace) -> EventFilter:
    """Проверить конфигурацию до чтения файлов и тем более записи отчёта."""
    if args.top < 1:
        raise CLIConfigError("--top должен быть положительным целым числом")
    if args.output is not None and args.output.exists():
        for path in args.inputs:
            if args.output.samefile(path):
                raise CLIConfigError(f"--output указывает на входной файл {path}")
    if args.source is not None and not args.source.strip():
        raise CLIConfigError("--source не может быть пустым")
    try:
        since = parse_timestamp(args.since) if args.since is not None else None
        until = parse_timestamp(args.until) if args.until is not None else None
    except InvalidTimestampError as error:
        raise CLIConfigError(f"Ошибка в границах времени: {error}") from error
    if since is not None and until is not None and since > until:
        raise CLIConfigError("--since не может быть позже --until")
    return EventFilter(since, until, args.level, args.source)


def main() -> int:
    """Запустить анализ и вернуть оболочке код завершения."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args()
    try:
        filters = _validate(args)
        stats = analyze_files(
            args.inputs, args.format, skip_invalid=args.skip_invalid, filters=filters
        )
        if args.output is None:
            write_report(stats, sys.stdout, args.report_format, args.top)
        else:
            with args.output.open("w", encoding="utf-8", newline="") as output:
                write_report(stats, output, args.report_format, args.top)
    except (StreamStatsError, OSError) as error:
        print(f"Ошибка — {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
