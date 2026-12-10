# Качество маршрутной сети Санкт-Петербурга

Инструменты и результаты курсового проекта по анализу расписания GTFS.

## Данные

Для расчётов используется зафиксированная версия фида Санкт-Петербурга.
Её дата, размер, SHA-256 и ссылка на выпуск перечислены в
[data/FEED_VERSION.md](data/FEED_VERSION.md). Сам архив сохранён в
`data/2026-12-07/ru-spb-feed.zip`, чтобы результаты Б1 оставались
воспроизводимыми после обновления релиза `latest`.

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

## Разработка

Установить зависимости и запустить проверки:

```bash
uv sync && uv run pytest
```

Структура репозитория, сигнатуры и правила оформления результатов — в
[CONTRIBUTING.md](CONTRIBUTING.md).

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
