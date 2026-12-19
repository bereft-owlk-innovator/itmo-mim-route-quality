"""Как меняется ожидание при том же числе отправлений на опорной остановке."""
from collections.abc import Iterator

from rq.gtfs_tools import Feed
from rq.policy_compare import Objects
from rq.route import direction_series, route_metrics


COLUMNS = (
    "date", "day_type", "route_id", "route_name", "direction_id", "stop_id", "stop_name",
    "window", "start_s", "end_s", "departures", "first_s", "last_s",
    "max_gap_s", "wait_s", "move_from_s", "move_to_s", "one_wait_s", "one_saving_s",
    "even_max_gap_s", "even_wait_s", "even_saving_s", "even_moved", "even_max_shift_s",
)


def even_departures(times: list[int]) -> list[int]:
    """Распределить отсортированные отправления между первым и последним с точностью до секунды."""
    gaps = len(times) - 1
    if gaps < 2:
        return times.copy()
    span = times[-1] - times[0]
    return [times[0] + (i * span + gaps // 2) // gaps for i in range(len(times))]


def best_single_move(times: list[int]) -> list[int]:
    """Сдвинуть одно внутреннее отправление без изменения порядка рейсов."""
    result = times.copy()
    if len(times) < 3:
        return result

    # Сдвиг к середине между соседями уменьшает сумму квадратов двух интервалов
    # на floor((h1 - h2)² / 2). При разнице в одну секунду выигрыша нет.
    def imbalance(i):
        return abs((times[i] - times[i - 1]) - (times[i + 1] - times[i]))

    index = max(range(1, len(times) - 1), key=imbalance)
    if imbalance(index) > 1:
        result[index] = (times[index - 1] + times[index + 1]) // 2
    return result


def comparison_rows(feed: Feed, objects: Objects) -> Iterator[tuple]:
    series = direction_series(feed, objects.days, objects.windows, set(objects.routes))
    for (route, direction, stop), by_day in sorted(series.items()):
        for kind, day in objects.days.items():
            for window, (start, end) in objects.windows.items():
                times = sorted(t for t in by_day.get(kind, ()) if start <= t < end)
                single = best_single_move(times)
                even = even_departures(times)
                base = route_metrics(times, start, end)
                one = route_metrics(single, start, end)
                full = route_metrics(even, start, end)
                move = next(((a, b) for a, b in zip(times, single) if a != b), (None, None))
                shifts = [abs(a - b) for a, b in zip(times, even) if a != b]
                yield (
                    day.isoformat(), kind, route, feed.route_name(route), direction, stop,
                    feed.stops[stop]["stop_name"].strip(), window, start, end, len(times),
                    times[0] if times else None, times[-1] if times else None,
                    base.max_gap_s, base.truncated_wait_s, *move, one.truncated_wait_s,
                    base.truncated_wait_s - one.truncated_wait_s,
                    full.max_gap_s, full.truncated_wait_s, base.truncated_wait_s - full.truncated_wait_s,
                    len(shifts), max(shifts, default=0),
                )
