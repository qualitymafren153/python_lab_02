"""Наблюдение за текстовым файлом, который пополняется в конце."""

from collections.abc import Generator
from pathlib import Path
from threading import TIMEOUT_MAX, Event

from .constants import POLL_INTERVAL


def follow(
    path: Path, *, stop: Event | None = None, poll_interval: float = POLL_INTERVAL
) -> Generator[str, None, None]:
    """Выдавать полные строки UTF-8 с начала файла до сигнала остановки."""
    if not 0 < poll_interval <= TIMEOUT_MAX:
        raise ValueError("Недопустимый интервал ожидания.")
    if stop is None:
        stop = Event()

    pending = bytearray()
    with path.open("rb") as stream:
        while not stop.is_set():
            fragment = stream.readline()
            if not fragment:
                stop.wait(poll_interval)
                continue

            # Запись может оборваться даже посреди многобайтового символа.
            pending.extend(fragment)
            if fragment.endswith(b"\n"):
                line = pending.decode("utf-8")
                pending.clear()
                yield line
