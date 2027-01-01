"""Проверки frequencies.txt и сравнение числа рейсов на дату обслуживания."""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from rq.gtfs_tools import Feed, parse_time
from rq.qa.calendar import FEED_DATE, active_trips_by_day, pick_typical_days, service_active
from rq.qa.problems import Problem, sample_trips

CALENDAR_MODE = "ignore_end_date"
HIGH_DAILY_COUNT = 1000
TIME = re.compile(r"[0-9]{1,2}:[0-5][0-9]:[0-5][0-9]")


@dataclass(frozen=True)
class FrequencyWindow:
    trip_id: str
    start: int
    end: int
    headway: int
    exact_times: str

    @property
    def departures(self) -> int:
        return (self.end - self.start + self.headway - 1) // self.headway


@dataclass(frozen=True)
class RouteDay:
    date: dt.date
    route_id: str
    route_name: str
    trips_without_expansion: int
    trips_with_expansion: int


def _window(row: dict[str, str]) -> FrequencyWindow | None:
    if None in row:  # DictReader хранит лишние поля под ключом None.
        return None
    start_text = row.get("start_time") or ""
    end_text = row.get("end_time") or ""
    headway_text = row.get("headway_secs") or ""
    if not (TIME.fullmatch(start_text) and TIME.fullmatch(end_text)):
        return None
    try:
        headway = int(headway_text)
    except ValueError:
        return None
    start, end = parse_time(start_text), parse_time(end_text)
    if start >= end or headway <= 0:
        return None
    return FrequencyWindow(row.get("trip_id") or "", start, end, headway, row.get("exact_times") or "0")


def check_frequencies(feed: Feed) -> list[Problem]:
    """Считает все строки группы дублей и уникальные затронутые рейсы и маршруты."""
    rows = feed.frequency_rows
    groups = defaultdict(list)
    keys = defaultdict(list)
    shared_windows = defaultdict(list)
    by_trip = defaultdict(list)
    invalid = set()
    unknown = set()
    suspicious_headway = set()
    bad_exact_end = set()
    exact_values = defaultdict(set)

    for i, row in enumerate(rows):
        trip_id = row.get("trip_id") or ""
        trip = feed.trips.get(trip_id)
        if trip is None:
            unknown.add(i)
        if None not in row:
            groups[tuple(row.values())].append(i)
        exact = row.get("exact_times") or ""
        exact_values[exact].add(i)
        window = _window(row)
        if window is None:
            invalid.add(i)
            # Ключ остаётся проверяемым при ошибке в других полях строки.
            start = row.get("start_time") or ""
            if TIME.fullmatch(start):
                keys[trip_id, parse_time(start)].append(i)
            continue
        keys[trip_id, window.start].append(i)
        by_trip[trip_id].append((window.start, window.end, i))
        if not 60 <= window.headway <= 7200:
            suspicious_headway.add(i)
        if exact == "1" and (window.end - window.start) % window.headway == 0:
            bad_exact_end.add(i)
        if trip is not None and exact in ("", "0", "1"):
            scope = (trip["route_id"], trip["service_id"], trip.get("direction_id", ""))
            shared_windows[scope, window.start, window.end, window.headway, window.exact_times].append(i)

    overlaps = set()
    for windows in by_trip.values():
        latest_end, latest_index = -1, -1
        for start, end, i in sorted(windows):
            if start < latest_end:
                overlaps.update((i, latest_index))
            if end > latest_end:
                latest_end, latest_index = end, i

    shared_indices = set()
    shared_pair = ()
    for indices in shared_windows.values():
        trip_ids = {rows[i]["trip_id"] for i in indices}
        if len(trip_ids) > 1:
            shared_indices.update(indices)
            if not shared_pair:
                shared_pair = sample_trips(trip_ids)

    def problem(code: str, description: str, indices: set[int], examples: tuple[str, ...] = ()) -> Problem:
        trips = {rows[i].get("trip_id") for i in indices} & feed.trips.keys()
        routes = {feed.trips[trip_id]["route_id"] for trip_id in trips}
        return Problem(f"frequencies_{code}", description, "frequencies row",
                       len(indices), len(trips), len(routes), examples or sample_trips(trips))

    return [
        problem("duplicate_rows", "Полностью одинаковые строки", {i for group in groups.values() if len(group) > 1 for i in group}),
        problem("duplicate_keys", "Повтор ключа (trip_id, start_time)", {i for group in keys.values() if len(group) > 1 for i in group}),
        problem("overlapping_windows", "Окна одного trip_id пересекаются", overlaps),
        problem("shared_windows", "Одно окно и интервал у разных trip_id маршрута, направления и сервиса",
                shared_indices, shared_pair),
        problem("trip_undefined", "trip_id отсутствует в trips.txt", unknown),
        problem("invalid_window", "Некорректное время, окно, headway_secs или лишние поля", invalid),
        problem("unusual_headway", "Положительный интервал вне 60–7200 секунд", suspicious_headway),
        problem("exact_times_empty", "exact_times пуст или отсутствует", exact_values[""]),
        problem("exact_times_zero", "exact_times = 0: интервальное обслуживание", exact_values["0"]),
        problem("exact_times_one", "exact_times = 1: расписание с равным шагом", exact_values["1"]),
        problem("exact_times_invalid", "Недопустимое значение exact_times", set().union(*(
            indices for value, indices in exact_values.items() if value not in ("", "0", "1")
        ))),
        problem("exact_end_on_grid", "Для exact_times = 1 конец окна совпадает с шагом отправлений", bad_exact_end),
    ]


def compare_route_days(feed: Feed, days: tuple[dt.date, ...]) -> list[RouteDay]:
    """Один активный trip_id или сумма отправлений в его полуоткрытых окнах.

    Буквальный сценарий суммирует все пригодные окна, включая дубли.
    Если у рейса есть записи, но все окна непригодны, он даёт ноль отправлений.
    """
    expanded = Counter()
    for row in feed.frequency_rows:
        trip_id = row.get("trip_id") or ""
        window = _window(row)
        expanded[trip_id] += window.departures if window is not None else 0

    result = []
    for day in sorted(set(days)):
        active_services = {
            service for service in {trip["service_id"] for trip in feed.trips.values()}
            if service_active(feed, service, day, CALENDAR_MODE)
        }
        baseline = Counter()
        literal = Counter()
        for trip_id, trip in feed.trips.items():
            if trip["service_id"] in active_services:
                route_id = trip["route_id"]
                baseline[route_id] += 1
                literal[route_id] += expanded.get(trip_id, 1)
        result.extend(
            RouteDay(day, route_id, feed.route_name(route_id), baseline[route_id], literal[route_id])
            for route_id in sorted(feed.routes.keys() | baseline.keys())
        )
    return result


def compare_typical_route_days(feed: Feed) -> list[RouteDay]:
    activity = active_trips_by_day(feed, FEED_DATE, mode=CALENDAR_MODE)
    return compare_route_days(feed, pick_typical_days(feed, activity, FEED_DATE))
