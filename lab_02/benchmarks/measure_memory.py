"""Сравнить пиковые выделения Python при анализе двух размеров CSV."""

import platform
import tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory

from streamstats.analysis import analyze_files
from streamstats.constants import EVENT_FIELDS


def measure(path: Path, size_mib: int) -> None:
    """Создать CSV с записями по 1 КиБ, затем измерить только анализ."""
    row = b"2026-10-20T10:00:00Z,ERROR,api,".ljust(1023, b"x") + b"\n"
    rows = size_mib * 1024
    with path.open("wb") as stream:
        stream.write((",".join(EVENT_FIELDS) + "\n").encode())
        for _ in range(rows):
            stream.write(row)

    tracemalloc.start()
    try:
        stats = analyze_files([path], "csv")
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    if stats.total != rows or stats.errors_by_source != {"api": rows}:
        raise RuntimeError("Контрольное число событий не совпало")
    print(f"{path.stat().st_size:,} байт | {stats.total:,} событий | пик {peak:,} байт")


def main() -> None:
    """Не включать создание файла, импорт кодека или вывод в измеряемый участок."""
    print(
        f"Python {platform.python_version()}, {platform.system()} {platform.machine()}"
    )
    with TemporaryDirectory() as directory:
        path = Path(directory) / "events.csv"
        path.touch()
        analyze_files([path], "csv")
        for size in (16, 512):
            measure(path, size)


if __name__ == "__main__":
    main()
