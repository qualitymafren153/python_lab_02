"""Проверки наблюдения за файлом и чтения бинарных записей."""

from io import BytesIO
from pathlib import Path
from threading import Event as StopEvent

import pytest

from streamstats.binary import encode_event, iter_binary
from streamstats.constants import BINARY_HEADER, MAX_RECORD_BYTES
from streamstats.errors import InvalidEventError
from streamstats.follow import follow
from streamstats.models import Event


def test_follow_split_utf8(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Дописать вторую половину буквы и конец строки в момент ожидания."""
    path = tmp_path / "events.log"
    text = "ёж\r\n".encode()
    path.write_bytes(b"first\n" + text[:1])
    stop = StopEvent()

    def append_rest(timeout: float) -> None:
        """Заменить ожидание записью в тот же файл ровно один раз."""
        assert timeout > 0
        assert path.stat().st_size == len(b"first\n") + 1
        with path.open("ab") as stream:
            stream.write(text[1:])

    monkeypatch.setattr(stop, "wait", append_rest)
    lines = follow(path, stop=stop)
    assert next(lines) == "first\n"
    assert next(lines) == "ёж\r\n"
    stop.set()
    assert next(lines, None) is None


def test_follow_stop_at_eof(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """По сигналу остановки фрагмент без перевода строки остаётся невыданным."""
    path = tmp_path / "events.log"
    path.write_text("фрагмент", encoding="utf-8")
    stop = StopEvent()
    monkeypatch.setattr(stop, "wait", lambda timeout: stop.set())
    assert next(follow(path, stop=stop), None) is None
    assert stop.is_set()


def test_follow_rejects_busy_wait(tmp_path: Path) -> None:
    """Нулевой интервал привёл бы к непрерывному опросу файла."""
    with pytest.raises(ValueError, match="интервал"):
        next(follow(tmp_path / "log", poll_interval=0))


def test_binary_round_trip(tmp_path: Path) -> None:
    """Каждый next читает одну запись, предыдущая сохраняет свои значения."""
    fields = {"timestamp": "2026-09-01T10:00:00Z", "level": "ERROR", "source": "БД"}
    first = Event.from_mapping({**fields, "message": "Сбой\nсети"})
    second = Event.from_mapping({**fields, "message": ""})
    path = tmp_path / "events.bin"
    data = encode_event(first)
    path.write_bytes(data + encode_event(second))
    with path.open("rb") as stream:
        events = iter_binary(stream)
        saved = next(events)
        assert stream.tell() == len(data)
        assert next(events) == second
        assert saved == first
        assert next(events, None) is None


def test_binary_short_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    """Прочитать вручную собранную запись по одному байту за вызов."""
    header = b"\x14\x04\x00\x01\x00\x00\x00\x00"
    stream = BytesIO(header + b"2026-09-01T10:00:00ZINFOa")
    readinto = stream.readinto

    def read_one_byte(target: memoryview) -> int:
        """Имитировать источник, который отдал меньше данных, чем запрошено."""
        return readinto(target[:1])

    monkeypatch.setattr(stream, "readinto", read_one_byte)
    event = next(iter_binary(stream))
    assert (event.level, event.source, event.message) == ("INFO", "a", "")


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"\x01", "заголовок"),
        (BINARY_HEADER.pack(1, 1, 1, 1) + b"ab", "данные"),
        (BINARY_HEADER.pack(0, 0, 0, MAX_RECORD_BYTES + 1), "размер"),
        (BINARY_HEADER.pack(0, 0, 1, 0) + b"\xff", "source"),
        (BINARY_HEADER.pack(20, 4, 1, 0) + b"2026-09-01T10:00:00ZFAKEa", "level"),
    ],
)
def test_binary_corrupt_record(data: bytes, reason: str) -> None:
    """Отклонить усечение, превышение лимита, неверный UTF-8 и уровень."""
    with pytest.raises(InvalidEventError, match=reason):
        next(iter_binary(BytesIO(data)))


def test_binary_too_long_source() -> None:
    """Длина источника в байтах должна помещаться в два байта заголовка."""
    event = Event.from_mapping(
        {
            "timestamp": "2026-09-01T10:00:00Z",
            "level": "INFO",
            "source": "я" * 32768,
            "message": "",
        }
    )
    with pytest.raises(InvalidEventError, match="заголовок"):
        encode_event(event)
