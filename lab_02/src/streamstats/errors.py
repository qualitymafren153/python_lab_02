"""Ожидаемые ошибки анализатора."""


class StreamStatsError(Exception):
    """Базовая ошибка streamstats."""


class UnsupportedFormatError(StreamStatsError):
    """Для указанного формата нет парсера."""


class InvalidEventError(StreamStatsError):
    """Запись повреждена или нарушает требования к полям события."""


class InvalidTimestampError(InvalidEventError):
    """Поле timestamp не содержит допустимого момента времени."""


class CLIConfigError(StreamStatsError):
    """Параметры команды несовместимы или имеют неверное значение."""
