# Качество маршрутной сети Санкт-Петербурга

Инструменты и результаты курсового проекта по анализу расписания GTFS.

## Данные

Для расчётов используется зафиксированная версия фида Санкт-Петербурга.
Её дата, размер, SHA-256 и ссылка на выпуск перечислены в
[data/FEED_VERSION.md](data/FEED_VERSION.md). Для воспроизведения расчётов нужен исходный
`data/2026-12-07/ru-spb-feed.zip` из рабочей копии проекта. Большой фид
в архив для сдачи не включается. Сверьте SHA-256 перед запуском, поскольку
содержимое релиза `latest` меняется.

Проверка фида:

```bash
uv run python scripts/explore.py data/2026-12-07/ru-spb-feed.zip --info
```

Пример поиска остановки:

```bash
uv run python scripts/explore.py data/2026-12-07/ru-spb-feed.zip --find "купчино"
```

Очищенный фид строится из архива командой (данные в `data/clean/` не коммитятся):

```bash
uv run python scripts/t1_clean.py
```

Расчёты по умолчанию читают `data/clean/`, проверки качества — исходный архив.

## Проверка качества расписания

Для повторного расчёта нужен исходный архив `data/2026-12-07/ru-spb-feed.zip`
из [описания версии](data/FEED_VERSION.md). Подготовка `data/clean/` не требуется.
Из корня проекта выполните

```bash
uv sync --frozen
uv run python scripts/table_qa_problems.py
uv run pytest -q
```

[Общая таблица](results/tables/qa_problems.csv) содержит число затронутых записей
(`records`), уникальных рейсов (`trips`) и маршрутов (`routes`). Единица подсчёта задана
в `unit`. В `example_trip_ids` приведены до двух идентификаторов через `;`. Если затронутых
рейсов нет, поле остаётся пустым.

Проверки `stop_times_*` охватывают полные дубли рейсов, точные и близкие отправления
(разница 1–60 с), разрывы и повторы `stop_sequence`, убывание времени и пропуски прибытия
или отправления. Правила и примеры приведены в [§ 3.3.1 отчёта](report/sections/03_task1.md).
## Предварительный выбор объектов команды № 2

[Конфигурация](config/objects.yaml) и [обоснование выбора](assumptions.md)
охватывают Выборгский, Калининский и Колпинский районы. После очистки фида
выполните из корня проекта

```bash
uv run python scripts/table_object_pairs.py
uv run python scripts/table_district_routes.py
```

Первая команда сверяет обе даты с T07, проверяет маршруты и окна, районы
всех платформ и пять пар. В [таблице T16](results/tables/object_pairs.csv)
для каждой пары и даты указаны минимум пересадок и признак выезда за пределы
районов команды (`outside = 1`). Вторая команда рассчитывает
[показатели маршрутов команды](results/tables/district_routes.csv)
из `district_routes` и проверяет районы опорных остановок.

Для исходного сравнения политик и показателей сохраняется выборка `routes`.
Пары предварительного отбора находятся в `pairs`, пары раздела 7 — в
`journeys.pairs` и `journey_pairs`.

## Задание 3. Показатели маршрутов

Из корня проекта выполните

```bash
uv sync
uv run python scripts/t1_clean.py
uv run python scripts/t3_routes.py
```

Если очищенный фид уже построен из той же версии, достаточно последней команды.
Скрипт загружает расписание через `load_feed("clean")` с политикой
`keep_trips`, проверяет районы
остановок и сохраняет [таблицу](results/tables/t3_routes.csv) и
[график](results/figures/t3_routes.png) для [раздела 5](report/sections/05_task3.md).
Рисунок строится по сохранённой таблице. В CSV указаны также названия остановок,
границы окон и частота отправлений в час.

В [конфигурации](config/objects.yaml) используются `district_routes`, `days`
и `windows`. В этом проекте пять маршрутов, два направления,
два окна и две даты дают 40 строк. Если в календаре нет рейсов на выбранный
выходной, расчёт пропускает эту дату. Пустое окно в действующий день остаётся
в таблице с нулём отправлений.

Отдельная команда `uv run python scripts/t3_routes.py --comparison` воспроизводит
[таблицу](results/tables/route_metrics.csv) и [график](results/figures/data_metrics.png)
для исходного списка `routes`. Эту выборку используют разделы 3, 8 и 9.4.

## Разработка

Установить зависимости и запустить проверки:

```bash
uv sync && uv run pytest
```

Структура репозитория, сигнатуры и правила оформления результатов — в
[CONTRIBUTING.md](CONTRIBUTING.md).

### Выравнивание интервалов без добавления рейсов

После очистки фида запустите из корня проекта

```bash
uv run python scripts/table_headway.py
```

[Таблица](results/tables/headway.csv) сравнивает исходное расписание, сдвиг
одного отправления и полное выравнивание на остановках из раздела 5.
Примеры и ограничения приведены в [разделе 9.4](report/sections/09_4_headway.md).

### Движок поездок с пересадкой

`journey(feed, origin, dest, t_depart, slack_s, day=day)` принимает `stop_id`
и секунды от начала даты обслуживания. Для серии запросов на одну дату
`JourneyPlanner(feed, day).profiles(origin, dest, slack_s)` строит профили для
прямого варианта и одной пересадки. `profile.at(t_depart)` возвращает поездку
с минимальным временем прибытия или `None`.
[Определение допустимой поездки](report/sections/07_task5.md)


### Проверка показателей поездок

Контрольные расписания и определения показателей описаны в
[карточках поездки](report/sections/02_journey_cards.md).

```bash
uv run python scripts/table_journey_synthetic.py
```

### Пять пар остановок и дневные профили

После очистки фида выполните из корня проекта по порядку

```bash
uv run python scripts/table_journey_graph.py
uv run python scripts/table_journey_profiles.py
uv run python scripts/table_journey_comparison.py
uv run python scripts/figure_journey_parnas_grazhdanskiy.py
uv run python scripts/figure_journey_kolpino_rybatskoe.py
```

Пары, даты, окна и параметры пересадки заданы в [конфигурации](config/objects.yaml)
в полях `days` и `journeys`. [Разделы 7.3 и 7.4](report/sections/07_task5.md)
содержат обоснование выбора пар, таблицу и графики времени в пути.
