"""Поток бинарных событий с четырьмя длинами полей в заголовке."""

from collections.abc import Iterator
from io import BufferedIOBase
from struct import error as StructError

from .constants import BINARY_HEADER, EVENT_FIELDS, MAX_RECORD_BYTES
from .errors import InvalidEventError
from .models import Event


def encode_event(event: Event) -> bytes:
    """Собрать бинарную запись из одного проверенного события."""
    values = (event.timestamp.isoformat(), event.level, event.source, event.message)
    fields = [value.encode("utf-8") for value in values]
    sizes = [len(field) for field in fields]
    if sum(sizes) > MAX_RECORD_BYTES:
        raise InvalidEventError("Превышен размер бинарной записи.")
    try:
        header = BINARY_HEADER.pack(*sizes)
    except StructError as error:
        raise InvalidEventError("Длина поля не помещается в заголовок.") from error
    return header + b"".join(fields)


def _fill(stream: BufferedIOBase, target: memoryview) -> int:
    """Заполнить участок буфера даже при коротких чтениях и вернуть число байтов."""
    offset = 0
    while offset < len(target):
        count = stream.readinto(target[offset:])
        if not count:
            break
        offset += count
    return offset


def _decode(body: memoryview, sizes: tuple[int, ...]) -> Event:
    """Декодировать поля прямо из срезов общего буфера."""
    values = {}
    offset = 0
    for name, size in zip(EVENT_FIELDS, sizes, strict=True):
        part = body[offset : offset + size]
        try:
            values[name] = str(part, "utf-8")
        except UnicodeDecodeError as error:
            raise InvalidEventError(f"Поле {name} содержит неверный UTF-8.") from error
        offset += size
    return Event.from_mapping(values)


def iter_binary(stream: BufferedIOBase) -> Iterator[Event]:
    """Читать из открытого бинарного потока по одному событию до конца данных."""
    header = memoryview(bytearray(BINARY_HEADER.size))
    body = memoryview(bytearray())
    while count := _fill(stream, header):
        if count != len(header):
            raise InvalidEventError("Оборван заголовок бинарной записи.")
        sizes = BINARY_HEADER.unpack(header)
        size = sum(sizes)
        if size > MAX_RECORD_BYTES:
            raise InvalidEventError("Превышен размер бинарной записи.")
        if size > len(body):
            body = memoryview(bytearray(size))
        if _fill(stream, body[:size]) != size:
            raise InvalidEventError("Оборваны данные бинарной записи.")
        yield _decode(body, sizes)
