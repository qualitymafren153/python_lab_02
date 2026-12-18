"""Два способа записать уже рассчитанный отчёт."""

import csv
import json
from datetime import datetime
from typing import TextIO

from .analysis import Statistics
from .constants import DEFAULT_TOP
from .errors import UnsupportedFormatError


def _iso(moment: datetime | None) -> str | None:
    """Сохранить пустую границу или обозначить пояс UTC буквой Z."""
    return moment.isoformat().replace("+00:00", "Z") if moment is not None else None


def build_report(stats: Statistics, top: int = DEFAULT_TOP) -> dict[str, object]:
    """Собрать один набор показателей для JSON и CSV."""
    return {
        "total": stats.total,
        "by_level": dict(stats.by_level),
        "by_source": dict(stats.by_source),
        "top_error_sources": [
            {"source": name, "count": count} for name, count in stats.top_sources(top)
        ],
        "first_timestamp": _iso(stats.first_timestamp),
        "last_timestamp": _iso(stats.last_timestamp),
        "skipped_invalid": stats.skipped_invalid,
    }


def write_report(
    stats: Statistics,
    stream: TextIO,
    report_format: str = "json",
    top: int = DEFAULT_TOP,
) -> None:
    """Записать отчёт в уже открытый поток, не закрывая его."""
    report = build_report(stats, top)
    if report_format == "json":
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        return
    if report_format != "csv":
        raise UnsupportedFormatError(f"Неизвестный формат отчёта {report_format!r}")

    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(("metric", "key", "value"))
    for metric, value in report.items():
        if isinstance(value, dict):
            for key, count in value.items():
                writer.writerow((metric, key, count))
        elif isinstance(value, list):
            for entry in value:
                writer.writerow((metric, entry["source"], entry["count"]))
        else:
            writer.writerow((metric, "", value))
