"""Проверки исходного stop_times.txt без разворачивания frequencies.txt."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from rq.gtfs_tools import Feed, StopTime
from rq.qa.problems import Problem, sample_trips

NEAR_SECONDS = 60


@dataclass
class _Hits:
    records: int = 0
    trip_ids: set[str] = field(default_factory=set)
    pair: tuple[str, ...] = ()

    def add(self, trip_id: str) -> None:
        self.records += 1
        self.trip_ids.add(trip_id)


def _check_rows(trip_id: str, rows: list[StopTime], hits: dict[str, _Hits]) -> None:
    """Feed выдаёт строки по числовому stop_sequence, включая повторяющиеся номера."""
    previous_time = None
    for i, row in enumerate(rows):
        if i and row.seq - rows[i - 1].seq > 1:
            hits["sequence_gap"].add(trip_id)
        if (
            (i > 0 and row.seq == rows[i - 1].seq)
            or (i + 1 < len(rows) and row.seq == rows[i + 1].seq)
        ):
            hits["sequence_duplicate"].add(trip_id)

        if row.arr is None:
            hits["arrival_missing"].add(trip_id)
        if row.dep is None:
            hits["departure_missing"].add(trip_id)

        # Идём по известным событиям «прибытие, отправление, прибытие, …».
        # Два уменьшения времени в одной строке дают одну затронутую запись.
        backwards = False
        for time in (row.arr, row.dep):
            if time is not None:
                if previous_time is not None and time < previous_time:
                    backwards = True
                previous_time = time
        if backwards:
            hits["non_monotone"].add(trip_id)


def _check_departures(events: list[tuple[int, str]], exact: _Hits, near: _Hits) -> None:
    """Сравниваем разные рейсы на одной остановке. Считаем строки, а не пары."""
    events.sort()
    exact_rows, near_rows = set(), set()
    for i, (time, trip_id) in enumerate(events):
        for j in range(i + 1, len(events)):
            other_time, other_id = events[j]
            if other_time - time > NEAR_SECONDS:
                break
            if trip_id == other_id:
                continue
            if time == other_time:
                found, indices = exact, exact_rows
            else:
                found, indices = near, near_rows
            indices.update((i, j))
            if not found.pair:
                found.pair = (trip_id, other_id)

    for found, indices in ((exact, exact_rows), (near, near_rows)):
        for index in indices:
            found.add(events[index][1])


def check_stop_times(feed: Feed) -> list[Problem]:
    """Проверяет все строки и сравнивает рейсы одного маршрута, направления и сервиса.

    Для сравнения отправлений нужны разные trip_id, общий stop_id и явные
    departure_time. Конечная исключена только из этой части проверки.
    """
    hits = defaultdict(_Hits)
    groups = defaultdict(list)
    for trip_id, rows in feed.stop_times.items():
        _check_rows(trip_id, rows, hits)
        trip = feed.trips.get(trip_id)
        if trip and rows:
            scope = (trip["route_id"], trip.get("direction_id") or "", trip["service_id"])
            groups[scope].append(trip_id)

    # Держим индекс отправлений только для одной группы, даже на полном фиде.
    for scope in sorted(groups):
        by_stop = defaultdict(list)
        signatures = defaultdict(list)
        for trip_id in sorted(groups[scope]):
            rows = feed.stop_times[trip_id]
            signature = tuple((row.stop_id, row.arr, row.dep) for row in rows)
            signatures[signature].append(trip_id)
            for row in rows[:-1]:
                if row.dep is not None:
                    by_stop[row.stop_id].append((row.dep, trip_id))

        for ids in signatures.values():
            if len(ids) > 1:
                duplicates = hits["duplicate_trip"]
                if not duplicates.pair:
                    duplicates.pair = tuple(ids[:2])
                for trip_id in ids:
                    duplicates.add(trip_id)
        for stop_id in sorted(by_stop):
            _check_departures(by_stop[stop_id], hits["duplicate_departure"], hits["near_departure"])

    def problem(code: str, description: str, unit: str = "stop_times row") -> Problem:
        found = hits[code]
        # Строки без связанного рейса учитываем только в records.
        trips = found.trip_ids & feed.trips.keys()
        routes = {feed.trips[tid]["route_id"] for tid in trips}
        return Problem(f"stop_times_{code}", description, unit, found.records,
                       len(trips), len(routes), found.pair or sample_trips(trips))

    return [
        problem("duplicate_trip", "Совпадает весь ряд остановок, прибытий и отправлений разных рейсов", "trip row"),
        problem("duplicate_departure", "Разные рейсы отправляются с одной остановки одновременно"),
        problem("near_departure", f"Отправления разных рейсов с одной остановки с разницей 1–{NEAR_SECONDS} с"),
        problem("sequence_gap", "Шаг stop_sequence больше единицы внутри рейса"),
        problem("sequence_duplicate", "Повтор stop_sequence внутри рейса"),
        problem("non_monotone", "Время прибытия или отправления меньше предыдущего известного времени"),
        problem("arrival_missing", "Пустое arrival_time"),
        problem("departure_missing", "Пустое departure_time"),
    ]
