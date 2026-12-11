from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class RouteMetrics:
    departures: int
    max_gap_s: int
    truncated_wait_s: float


def route_metrics(departures, start: int, end: int) -> RouteMetrics:
    """Времена в секундах от начала даты обслуживания; окно [start, end)."""
    if not 0 <= start < end:
        raise ValueError("Некорректное окно")

    inside = sorted(time for time in departures if start <= time < end)
    points = [start, *inside, end]
    gaps = [right - left for left, right in zip(points, points[1:])]
    return RouteMetrics(
        len(inside),
        max(gaps),
        sum(gap * gap for gap in gaps) / (2 * (end - start)),
    )


def direction_series(feed, days, windows, route_ids, anchors=None):
    """По одному фиксированному stop_id на направление, затем ряд на каждую дату.

    Рейсы размножаются по политике фида (`feed.trip_shifts`). `anchors` — ключи
    (route_id, direction_id, stop_id), выбранные раньше: так две политики сравниваются
    на одной и той же остановке.
    """
    times = defaultdict(lambda: defaultdict(list))
    for kind, day in days.items():
        for tid in feed.active_trips(day):
            trip = feed.trips[tid]
            rid, direction = trip["route_id"], trip.get("direction_id", "")
            if rid not in route_ids or direction not in ("0", "1"):
                continue
            seen = set()
            shifts = feed.trip_shifts(tid)
            for row in feed.stop_times.get(tid, ())[:-1]:
                t = row.dep if row.dep is not None else row.arr
                if t is None or row.stop_id not in feed.stops:
                    continue
                for shift in shifts:
                    event = (row.stop_id, row.seq, t + shift)
                    if event not in seen:
                        seen.add(event)
                        times[rid, direction, row.stop_id][kind].append(t + shift)

    if anchors is not None:
        return {key: times[key] for key in anchors}

    anchor = {}
    scores = {}
    for key, by_day in sorted(times.items()):
        counts = [
            sum(start <= time < end for time in by_day.get(kind, ()))
            for kind in days
            for start, end in windows.values()
        ]
        rank = (sum(n > 0 for n in counts), sum(counts))
        direction_key = key[:2]
        if direction_key not in scores or rank > scores[direction_key]:
            scores[direction_key] = rank
            anchor[direction_key] = key

    missing = route_ids - {rid for rid, _ in anchor}
    if missing:
        raise ValueError(
            f"Нет пригодных отправлений с direction_id 0/1 для маршрутов: {sorted(missing)}"
        )

    return {key: times[key] for key in anchor.values()}
