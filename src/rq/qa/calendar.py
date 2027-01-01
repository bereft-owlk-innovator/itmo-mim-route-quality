"""Проверки календаря: calendar.txt, calendar_dates.txt и их согласованность с trips.txt.

Загрузчик Feed читает календарь строго по спецификации. Здесь проверяется, что
из этого получается на реальном фиде, и сравниваются две трактовки дат действия:

- "spec" — как в спецификации: сервис действует только при start_date <= дата <= end_date;
- "ignore_end_date" — end_date не учитывается, сервис действует с start_date и без конца.
  Нужна, если end_date заведомо неверен (см. check_calendar).
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass

from rq.gtfs_tools import Feed
from rq.qa.problems import Problem, sample_trips

FEED_DATE = dt.date(2026, 12, 7)  # дата получения фида, см. data/FEED_VERSION.md
CALENDAR_MODES = ("spec", "ignore_end_date")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass(frozen=True)
class DayActivity:
    date: dt.date
    trips: int
    routes: int


def _service_stats(feed: Feed) -> dict[str, tuple[int, set[str]]]:
    """service_id -> (число рейсов, множество маршрутов) по trips.txt."""
    trips: dict[str, int] = defaultdict(int)
    routes: dict[str, set[str]] = defaultdict(set)
    for trip in feed.trips.values():
        trips[trip["service_id"]] += 1
        routes[trip["service_id"]].add(trip["route_id"])
    return {sid: (trips[sid], routes[sid]) for sid in trips}


def service_active(feed: Feed, service_id: str, day: dt.date, mode: str = "spec") -> bool:
    if mode not in CALENDAR_MODES:
        raise ValueError(f"Неизвестный режим календаря: {mode!r}, допустимо: {CALENDAR_MODES}")
    key = day.strftime("%Y%m%d")
    exception = feed.calendar_dates.get(service_id, {}).get(key)
    if exception in ("1", "2"):
        return exception == "1"
    row = feed.calendar.get(service_id)
    if not row or key < row["start_date"]:
        return False
    if mode == "spec" and key > row["end_date"]:
        return False
    return row[WEEKDAYS[day.weekday()]] == "1"


def active_trips_by_day(feed: Feed, center: dt.date, radius: int = 14, mode: str = "spec") -> list[DayActivity]:
    """Число действующих рейсов и маршрутов на каждую дату от center-radius до center+radius."""
    stats = _service_stats(feed)
    result = []
    for offset in range(-radius, radius + 1):
        day = center + dt.timedelta(days=offset)
        active = [stats[sid] for sid in stats if service_active(feed, sid, day, mode)]
        result.append(DayActivity(day, sum(n for n, _ in active), len(set().union(*(r for _, r in active)))))
    return result


def pick_typical_days(feed: Feed, activity: list[DayActivity], center: dt.date) -> tuple[dt.date, dt.date]:
    """Будний (вт–чт) и выходной (суббота) день, ближайшие к center.

    Берутся только даты без исключений в calendar_dates, на которых число рейсов
    максимально среди дней того же типа: сервисы с поздним start_date уже начали действовать.
    """
    exception_days = {d for dates in feed.calendar_dates.values() for d in dates}
    clean = [a for a in activity if a.date.strftime("%Y%m%d") not in exception_days]

    def pick(weekdays: tuple[int, ...]) -> dt.date:
        candidates = [a for a in clean if a.date.weekday() in weekdays]
        if not candidates:
            raise ValueError("В окне нет подходящих дат без исключений календаря")
        best = max(a.trips for a in candidates)
        return min((a for a in candidates if a.trips == best), key=lambda a: (abs((a.date - center).days), a.date)).date

    return pick((1, 2, 3)), pick((5,))


def _problem(problem_id: str, description: str, unit: str, feed: Feed, services: set[str], records: int) -> Problem:
    trips = {tid for tid, trip in feed.trips.items() if trip["service_id"] in services}
    routes = {feed.trips[tid]["route_id"] for tid in trips}
    return Problem(problem_id, description, unit, records, len(trips), len(routes), sample_trips(trips))


def check_calendar(feed: Feed, center: dt.date, radius: int = 14) -> list[Problem]:
    """Сверка calendar.txt, calendar_dates.txt и trips.txt; все числа пересчитываются заново."""
    trip_services = {t["service_id"] for t in feed.trips.values()}
    in_calendar = set(feed.calendar)
    in_dates = set(feed.calendar_dates)

    no_calendar = trip_services - in_calendar
    no_definition = trip_services - in_calendar - in_dates
    dates_without_calendar = in_dates - in_calendar
    inverted = {sid for sid, r in feed.calendar.items() if r["start_date"] > r["end_date"]}

    lo = (center - dt.timedelta(days=radius)).strftime("%Y%m%d")
    hi = (center + dt.timedelta(days=radius)).strftime("%Y%m%d")
    starts_inside = {sid for sid, r in feed.calendar.items() if lo < r["start_date"] <= hi}

    return [
        _problem("calendar_trip_service_without_calendar",
                 "service_id из trips.txt без строки в calendar.txt",
                 "service_id", feed, no_calendar, len(no_calendar)),
        _problem("calendar_trip_service_undefined",
                 "service_id из trips.txt нет ни в calendar.txt, ни в calendar_dates.txt",
                 "service_id", feed, no_definition, len(no_definition)),
        _problem("calendar_dates_service_without_calendar",
                 "service_id из calendar_dates.txt без строки в calendar.txt",
                 "calendar_dates row", feed, dates_without_calendar,
                 sum(len(feed.calendar_dates[s]) for s in dates_without_calendar)),
        _problem("calendar_inverted_window",
                 "start_date позже end_date: по спецификации сервис не действует ни в один день",
                 "calendar row", feed, inverted, len(inverted)),
        _problem("calendar_start_inside_window",
                 f"start_date внутри окна ±{radius} дней: число рейсов растёт по дням",
                 "calendar row", feed, starts_inside, len(starts_inside)),
    ]
