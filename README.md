# Лабораторная работа № 2. Потоковый анализатор файлов

Пакет `streamstats` читает журналы событий CSV и JSONL, проверяет записи и строит один отчёт по всем входным файлам. Работает на стандартной библиотеке Python.

[Установка и примеры](lab_02/README.md) · [Исходники](lab_02/src/) · [Тесты](lab_02/tests/) · [Отчёт](lab_02/report.pdf)

## Проверка

```bash
cd lab_02
uv sync --locked --no-editable --python 3.12
source .venv/bin/activate
python -m pytest
ruff check .
mypy src tests
```
