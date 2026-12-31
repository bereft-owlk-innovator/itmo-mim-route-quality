"""Показатели качества обслуживания транспортной сети."""

from collections import defaultdict
from statistics import fmean

from rq.gtfs_tools import is_monotone
from rq.route import route_metrics


def collect_times(feed, day):
    """
    Собирает времена отправлений по всем активным маршрутам.

    Ключ группировки:
        (stop_id, route_id, direction_id).

    Конечные остановки и запрещённые посадки исключаются.
    """

    no_pickup, _ = feed.stop_restrictions()

    times = defaultdict(list)

    for trip_id in feed.active_trips(day):
        rows = feed.stop_times.get(trip_id, ())

        if not rows or not is_monotone(rows):
            continue

        trip = feed.trips[trip_id]

        shifts = feed.trip_shifts(trip_id)

        # Последняя остановка рейса не рассматривается
        # как остановка отправления.
        for row in rows[:-1]:

            if (trip_id, row.seq) in no_pickup:
                continue

            if row.stop_id not in feed.stops:
                continue

            departure = (
                row.dep
                if row.dep is not None
                else row.arr
            )

            if departure is None:
                continue

            key = (
                row.stop_id,
                trip["route_id"],
                trip.get("direction_id") or "",
            )

            times[key].extend(
                departure + shift
                for shift in shifts
            )

    return times


def summarize(times, stops, start, end):
    """
    Агрегирует показатели по остановкам,
    административным районам и всей транспортной сети.

    Время ожидания возвращается в секундах.
    """

    # Показатели отдельных направлений на остановках.
    by_stop = defaultdict(list)

    for (stop_id, _, _), events in times.items():
        metrics = route_metrics(
            events,
            start,
            end,
        )

        by_stop[stop_id].append(metrics)

    if not by_stop:
        raise ValueError(
            "Нет доступных посадок за день"
        )

    # Группировка остановок по районам.
    groups = defaultdict(list)

    for stop_id, metrics in by_stop.items():
        district = stops[stop_id].get("district") or ""

        # Среднее ожидание по направлениям остановки.
        mean_wait = fmean(
            metric.truncated_wait_s
            for metric in metrics
        )

        # Количество направлений.
        direction_count = len(metrics)

        # Количество направлений без отправлений
        # в рассматриваемом временном окне.
        empty_count = sum(
            metric.departures == 0
            for metric in metrics
        )

        item = (
            mean_wait,
            direction_count,
            empty_count,
        )

        # Вся транспортная сеть GTFS.
        groups["network", ""].append(item)

        if district:
            # Отдельный административный район.
            groups["district", district].append(item)

            # Все остановки с определённым районом.
            groups["city", ""].append(item)

        else:
            # Остановки без определённого района.
            groups["unassigned", ""].append(item)

    # Формирование агрегированных результатов.
    for (level, district), items in sorted(groups.items()):
        waits, counts, empty = zip(*items)

        yield (
            level,
            district,
            len(items),
            sum(counts),
            sum(empty),
            fmean(waits),
        )
