# Версия GTFS-фида

- Дата получения: 2026-12-07
- Файл: `2026-12-07/ru-spb-feed.zip`
- Размер: 35 459 291 байт
- SHA-256: `4f895ef9c1f6458af10f13cfd9b887786eb3966c55b52f3784f7fd318e2b3a4b`
- Выпуск: <https://github.com/deevroman/ru-gtfs/releases/tag/latest>
- Архив выпуска: <https://github.com/deevroman/ru-gtfs/releases/download/latest/ru-spb-feed.zip>

Релиз `latest` может обновляться. Для воспроизводимости заданий Б1 и Б2
используется сохранённая в репозитории копия с указанной выше контрольной
суммой.

## Проверка

Команда:

```bash
uv run python scripts/explore.py data/2026-12-07/ru-spb-feed.zip --info
```

Результат на зафиксированной версии:

```text
Остановок: 8763, маршрутов: 547, рейсов: 128652
Даты календаря: ('20100308', '20261207')
Рейсов с frequencies.txt: 109364
```
