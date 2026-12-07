import datetime as dt

import pytest

from rq import DEFAULT_POLICY, load_feed
from rq.qa.calendar import active_trips_by_day, check_calendar, pick_typical_days, service_active
from rq.qa.problems import COLUMNS, write_problems

CALENDAR = """service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date
WD,1,1,1,1,1,0,0,20261101,20190101
WE,0,0,0,0,0,1,1,20261101,20190101
LATE,1,1,1,1,1,1,1,20261120,20261231
"""
CALENDAR_DATES = """service_id,date,exception_type
WD,20261104,2
WE,20261104,1
GHOST,20261105,1
"""
TRIPS = """route_id,service_id,trip_id
R1,WD,t1
R1,WD,t2
R2,WD,t3
R2,WE,t4
R3,LATE,t5
R4,NOCAL,t6
"""


@pytest.fixture
def feed(tmp_path):
    (tmp_path / "calendar.txt").write_text(CALENDAR, encoding="utf-8")
    (tmp_path / "calendar_dates.txt").write_text(CALENDAR_DATES, encoding="utf-8")
    (tmp_path / "trips.txt").write_text(TRIPS, encoding="utf-8")
    (tmp_path / "stops.txt").write_text("stop_id\n", encoding="utf-8")
    (tmp_path / "routes.txt").write_text("route_id\nR1\nR2\nR3\nR4\n", encoding="utf-8")
    return load_feed(DEFAULT_POLICY, tmp_path)


def test_inverted_window_is_inactive_by_spec_but_active_without_end_date(feed):
    day = dt.date(2026, 11, 16)  # понедельник
    assert not service_active(feed, "WD", day, "spec")
    assert service_active(feed, "WD", day, "ignore_end_date")
    assert not service_active(feed, "WD", dt.date(2026, 10, 30), "ignore_end_date")  # до start_date
    with pytest.raises(ValueError):
        service_active(feed, "WD", day, "unknown")


def test_exceptions_override_calendar(feed):
    holiday = dt.date(2026, 11, 4)  # среда
    assert not service_active(feed, "WD", holiday, "ignore_end_date")
    assert service_active(feed, "WE", holiday, "ignore_end_date")


def test_active_trips_by_day(feed):
    center = dt.date(2026, 11, 20)
    spec = active_trips_by_day(feed, center, radius=1, mode="spec")
    assert [(a.trips, a.routes) for a in spec] == [(0, 0), (1, 1), (1, 1)]  # только LATE, с 20.11
    relaxed = active_trips_by_day(feed, center, radius=1, mode="ignore_end_date")
    assert [d.date for d in relaxed] == [dt.date(2026, 11, 19), center, dt.date(2026, 11, 21)]
    assert [(a.trips, a.routes) for a in relaxed] == [(3, 2), (4, 3), (2, 2)]  # чт, пт, сб: WD=3 / WD+LATE / WE+LATE


def test_pick_typical_days_skips_exceptions_and_partial_days(feed):
    center = dt.date(2026, 11, 20)
    activity = active_trips_by_day(feed, center, radius=14, mode="ignore_end_date")
    weekday, weekend = pick_typical_days(feed, activity, center)
    # ср 19.11 ближе к центру, но на ней LATE ещё не действует и рейсов меньше максимума (4)
    assert weekday == dt.date(2026, 11, 24) and weekend == dt.date(2026, 11, 21)


def test_pick_typical_days_skips_exception_dates(feed):
    center = dt.date(2026, 11, 4)  # среда с исключением в calendar_dates
    activity = active_trips_by_day(feed, center, radius=1, mode="ignore_end_date")
    with pytest.raises(ValueError):  # в окне нет субботы
        pick_typical_days(feed, activity, center)
    wide = active_trips_by_day(feed, center, radius=7, mode="ignore_end_date")
    assert pick_typical_days(feed, wide, center)[0] == dt.date(2026, 11, 3)


def test_check_calendar_counts(feed):
    found = {p.problem_id: p for p in check_calendar(feed, dt.date(2026, 11, 20), radius=14)}
    assert found["calendar_trip_service_without_calendar"].records == 1
    assert (found["calendar_trip_service_without_calendar"].trips, found["calendar_trip_service_without_calendar"].routes) == (1, 1)
    assert found["calendar_trip_service_undefined"].records == 1
    assert found["calendar_dates_service_without_calendar"].records == 1
    assert found["calendar_dates_service_without_calendar"].trips == 0
    inverted = found["calendar_inverted_window"]
    assert (inverted.records, inverted.trips, inverted.routes) == (2, 4, 2)
    inside = found["calendar_start_inside_window"]
    assert (inside.records, inside.trips, inside.routes) == (1, 1, 1)


def test_write_problems_sorted(feed, tmp_path):
    out = write_problems(check_calendar(feed, dt.date(2026, 11, 20)), tmp_path / "qa.csv")
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(COLUMNS)
    ids = [line.split(",")[0] for line in lines[1:]]
    assert ids == sorted(ids)
