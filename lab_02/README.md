# Лабораторная работа № 2. Потоковый анализатор файлов

Пакет `streamstats` читает журналы событий CSV и JSONL, проверяет записи и строит один отчёт по всем входным файлам. Работает на стандартной библиотеке Python.

[Отчёт по работе](report.pdf)

## Установка на macOS и Linux

Нужны Python 3.12 или новее и `uv`. Если терминал открыт в корне репозитория, выполните команды ниже. Если уже в `lab_02`, пропустите первую строку.

```bash
cd lab_02
uv sync --locked --no-editable
source .venv/bin/activate
python -m streamstats --help
python -m streamstats analyze --help
```

Команда `uv sync` создаёт окружение из [uv.lock](uv.lock). Флаг `--no-editable` устанавливает копию пакета. **После правки исходников повторите** `uv sync --locked --no-editable`. В новом терминале достаточно перейти в `lab_02` и снова активировать окружение.

## Быстрый запуск

В [examples](examples/) уже есть входные данные. Все команды ниже запускаются из `lab_02`.

```bash
python -m streamstats analyze examples/events.csv --format csv --output report.json
cat report.json
python -m streamstats analyze examples/events.jsonl --format jsonl
python -m streamstats analyze examples/broken.jsonl --format jsonl --skip-invalid
```

Первые два анализа дают одинаковый отчёт. В файле `broken.jsonl` добавлена одна повреждённая строка. Будет одно предупреждение, счётчик `skipped_invalid` станет равен 1, все семь корректных событий попадут в результат.

```json
{
  "total": 7,
  "by_level": {"DEBUG": 1, "INFO": 1, "WARNING": 1, "ERROR": 3, "CRITICAL": 1},
  "by_source": {"api": 2, "веб": 3, "база": 2},
  "top_error_sources": [
    {"source": "база", "count": 2},
    {"source": "api", "count": 1},
    {"source": "веб", "count": 1}
  ],
  "first_timestamp": "2026-10-20T10:00:00Z",
  "last_timestamp": "2026-10-20T10:06:00Z",
  "skipped_invalid": 0
}
```

**Несколько файлов.** Перечислите пути через пробел и укажите один формат для всех. В этом примере события двух журналов суммируются. Получится 14 событий, 1 пропуск и 4 ошибки у источника `база`. Повторения засчитываются.

```bash
python -m streamstats analyze examples/events.jsonl examples/broken.jsonl --format jsonl --skip-invalid
```

## Какие данные принимаются

Входные файлы имеют кодировку UTF-8, возможен BOM. В JSONL каждая физическая строка содержит один объект. CSV начинается заголовком, разделитель — запятая. Порядок столбцов произвольный, дополнительные поля игнорируются. Для запятых, кавычек и переносов внутри поля действуют правила CSV.

| Поле | Правило |
|---|---|
| `timestamp` | Строка ISO 8601 с календарной датой и временем. Примеры — `2026-10-20T10:02:00Z`, `2026-10-20T13:02:00+03:00`. При отсутствии пояса принимается UTC. |
| `level` | Строго один из `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. Регистр важен. |
| `source` | Строка хотя бы с одним непробельным символом. Имя сохраняется как записано. |
| `message` | Строка, включая пустую. В отчёте хранятся только агрегаты. |

## Отчёт и ошибки

- `total`, `by_level` и `by_source` учитывают проверенные события, прошедшие фильтры. `top_error_sources` включает до пяти источников с хотя бы одной ошибкой. Для каждого суммируются `ERROR` и `CRITICAL`. При равенстве выше идёт меньшее имя в порядке сравнения строк Python.
- `first_timestamp` и `last_timestamp` — минимум и максимум по времени в UTC. Для пустого файла все счётчики равны 0, источники представлены `{}`, рейтинг — `[]`, обе метки — `null`.
- Без `--output` JSON печатается в stdout. При указании пути файл открывается для записи после успешного анализа. Запись поверх любого входа, в том числе через ссылку на него, запрещена.
- По умолчанию первая ошибка останавливает анализ. В stderr попадают номер файла, его путь, номер строки и причина. Код завершения равен 2. Для многострочной записи CSV указывается строка начала. Нумерация с единицы, заголовок CSV тоже считается.
- При `--skip-invalid` каждая пропущенная запись даёт `WARNING` в stderr и увеличивает `skipped_invalid`. Пустая строка внутри данных тоже ошибочна. Успешная обработка завершается с кодом 0. Отсутствие файла и непригодный заголовок CSV считаются ошибками всего файла. Без имён столбцов сопоставить поля нельзя.

Проверка строгого режима в терминале macOS или Linux даёт сообщение о строке 7 и код 2.

```bash
python -m streamstats analyze examples/broken.jsonl --format jsonl
echo $?
```

## Дополнительные задания

```bash
python -m streamstats analyze examples/events.csv --format csv --since 2026-10-20T10:02:00Z --until 2026-10-20T10:04:00Z --source база --level ERROR
python -m streamstats analyze examples/events.pipe --format pipe --top 2
python -m streamstats analyze examples/events.jsonl --format jsonl --report-format csv --output report.csv
python benchmarks/measure_memory.py
```

| Возможность | Как проверить |
|---|---|
| Ленивые фильтры | В первом примере совпадает одна запись в 10:03 UTC. Границы включены. Все условия действуют одновременно. |
| Реестр парсеров | Зарегистрирован формат `pipe` из лекции. Новая функция подключается через `register_parser`. Размер рейтинга меняется параметром `--top N`, где N — целое от 1. |
| Экспорт в CSV | Тот же отчёт представлен столбцами `metric,key,value`. Например, `by_source,веб,3`. Формат выхода задаёт `--report-format`. |
| Измерение памяти | Скрипт временно создаёт CSV объёмом до 512 МиБ плюс заголовок, проверяет число событий и удаляет временные данные. [Методика и результат](report.pdf). |
| Итератор дописываемого файла | Функция [follow](src/streamstats/follow.py) ждёт окончания строки. |
| Бинарные события | Функция [iter_binary](src/streamstats/binary.py) читает записи через `readinto` и `memoryview`. [Примеры и тесты](tests/test_challenges.py). |

## Проверка и структура

Три обязательные команды из задания и две дополнительные проверки выполняются при активном окружении.

```bash
python -m pytest
ruff check .
python -m streamstats --help
ruff format --check .
mypy src tests benchmarks
```

| Файл | Назначение |
|---|---|
| [`__main__.py`](src/streamstats/__main__.py) · [main.py](src/main.py) | CLI пакета и запуск той же функции из общего шаблона |
| [models.py](src/streamstats/models.py) · [constants.py](src/streamstats/constants.py) | Модель события, допустимые поля и уровни, время |
| [parsers.py](src/streamstats/parsers.py) | Парсеры, восстановление после ошибки, реестр форматов |
| [analysis.py](src/streamstats/analysis.py) | Файлы, фильтры, счётчики, рейтинг |
| [report.py](src/streamstats/report.py) · [errors.py](src/streamstats/errors.py) | Вывод отчётов и иерархия исключений |
| [tests](tests/) · [benchmarks](benchmarks/) | Проверки ядра, CLI и измерение памяти |
| [pyproject.toml](pyproject.toml) | Сборка, зависимости и настройки проверок |
