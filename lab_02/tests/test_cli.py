"""Интеграционные проверки установленного пакета в отдельном каталоге."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest


def run_cli(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Запустить CLI тем же интерпретатором, что и pytest."""
    return subprocess.run(
        [sys.executable, "-m", "streamstats", *args],
        cwd=directory,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


def assert_error(result: subprocess.CompletedProcess[str]) -> None:
    """Проверить код завершения и разделение потоков при ошибке."""
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.strip()
    assert "Traceback" not in result.stderr


def test_help(tmp_path: Path) -> None:
    """Справка доступна без входных файлов."""
    result = run_cli(tmp_path, "--help")
    assert result.returncode == 0
    assert "analyze" in result.stdout
    assert result.stderr == ""


def test_csv_to_json_file(tmp_path: Path) -> None:
    """Отчёт сохраняет кириллицу и учитывает заданный размер рейтинга."""
    data = (
        "timestamp,level,source,message\n"
        "2026-10-20T10:00:00Z,ERROR,сеть,Сбой\n"
        "2026-10-20T10:01:00Z,CRITICAL,база,Нет ответа\n"
        "2026-10-20T10:02:00Z,ERROR,база,Перезапуск\n"
    )
    path = tmp_path / "события.csv"
    path.write_text(data, encoding="utf-8")
    args = ("analyze", path.name, "--format", "csv")
    result = run_cli(tmp_path, *args, "--output", "report.json", "--top", "1")
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""
    text = (tmp_path / "report.json").read_text(encoding="utf-8")
    assert "сеть" in text
    assert json.loads(text)["top_error_sources"] == [{"source": "база", "count": 2}]
    assert path.read_text(encoding="utf-8") == data


def test_invalid_json_in_second_file(tmp_path: Path) -> None:
    """В строгом режиме старый отчёт цел, при пропуске учтена и строка 8."""
    line = (
        '{"timestamp":"2026-10-20T10:00:00Z","level":"INFO",'
        '"source":"сервер","message":"Запуск"}\n'
    )
    (tmp_path / "a.jsonl").write_text(line, encoding="utf-8")
    damaged = line * 6 + "{\n" + line.replace("сервер", "клиент")
    (tmp_path / "b.jsonl").write_text(damaged, encoding="utf-8")
    output = tmp_path / "report.json"
    output.write_text("{}", encoding="utf-8")
    args = ("analyze", "a.jsonl", "b.jsonl", "--format", "jsonl")

    strict = run_cli(tmp_path, *args, "--output", output.name)
    assert_error(strict)
    assert "Файл 2" in strict.stderr
    assert "b.jsonl" in strict.stderr
    assert "строка 7" in strict.stderr
    assert output.read_text(encoding="utf-8") == "{}"

    skipped = run_cli(tmp_path, *args, "--skip-invalid")
    assert skipped.returncode == 0
    assert "WARNING" in skipped.stderr
    assert "строка 7" in skipped.stderr
    report = json.loads(skipped.stdout)
    assert report["total"] == 8
    assert report["by_source"] == {"сервер": 7, "клиент": 1}
    assert report["skipped_invalid"] == 1


def test_invalid_timestamp(tmp_path: Path) -> None:
    """Диагностика даты содержит имя поля и номер строки с учётом шапки."""
    path = tmp_path / "events.csv"
    path.write_text(
        "timestamp,level,source,message\n2026-02-30T12:00:00Z,INFO,api,OK\n",
        encoding="utf-8",
    )
    result = run_cli(tmp_path, "analyze", path.name, "--format", "csv")
    assert_error(result)
    assert "timestamp" in result.stderr
    assert "строка 2" in result.stderr


@pytest.mark.parametrize("kind", ["direct", "symlink", "hardlink"])
def test_output_cannot_overwrite_second_input(tmp_path: Path, kind: str) -> None:
    """Защита распространяется на каждый вход и ссылки на него."""
    (tmp_path / "a.csv").touch()
    path = tmp_path / "b.csv"
    data = b"timestamp,level,source,message\n2026-10-20T12:00:00Z,INFO,api,OK\n"
    path.write_bytes(data)
    output = tmp_path / "report.json"
    if kind == "symlink":
        output.symlink_to(path)
    elif kind == "hardlink":
        output.hardlink_to(path)
    else:
        output = path
    args = ("analyze", "a.csv", path.name, "--format", "csv")
    result = run_cli(tmp_path, *args, "--output", output.name)
    assert_error(result)
    assert path.read_bytes() == data


def test_filtered_csv_report(tmp_path: Path) -> None:
    """Обе границы времени включены, уровень и источник проверяются вместе."""
    path = tmp_path / "events.csv"
    path.write_text(
        "timestamp,level,source,message\n"
        "2026-10-20T09:00:00Z,INFO,api,early\n"
        "2026-10-20T10:00:00Z,INFO,api,start\n"
        "2026-10-20T10:01:00Z,INFO,web,other source\n"
        "2026-10-20T10:02:00Z,ERROR,api,other level\n"
        "2026-10-20T11:00:00Z,INFO,api,end\n"
        "2026-10-20T12:00:00Z,INFO,api,late\n",
        encoding="utf-8",
    )
    interval = ("--since", "2026-10-20T10:00:00Z", "--until", "2026-10-20T11:00:00Z")
    filters = ("--level", "INFO", "--source", "api")
    args = ("analyze", path.name, "--format", "csv", *interval, *filters)
    result = run_cli(tmp_path, *args, "--report-format", "csv")
    assert result.returncode == 0
    assert result.stderr == ""
    rows = csv.DictReader(result.stdout.splitlines())
    assert rows.fieldnames == ["metric", "key", "value"]
    values = {(row["metric"], row["key"]): row["value"] for row in rows}
    assert values["by_source", "api"] == "2"
    assert values["total", ""] == "2"


@pytest.mark.parametrize(
    "options", [("--format", "xml"), ("--format", "csv", "--top", "0")]
)
def test_bad_options(tmp_path: Path, options: tuple[str, ...]) -> None:
    """Неизвестный формат и некорректный размер рейтинга дают код 2."""
    (tmp_path / "events.csv").touch()
    assert_error(run_cli(tmp_path, "analyze", "events.csv", *options))
