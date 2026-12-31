from dataclasses import astuple
from datetime import date

import pytest

from rq.gtfs_tools import StopTime, parse_time
from rq.route import direction_series, route_metrics, route_window_rows


class FakeFeed:
    """Минимальный загрузчик для direction_series: без чтения файлов."""

    def __init__(self, trips, stop_times, stops, active_by_day, shifts=None):
        self.trips = trips
        self.stop_times = stop_times
        self.stops = stops
        self._active_by_day = active_by_day
        self._shifts = shifts or {}

    def trip_shifts(self, trip_id):
        return self._shifts.get(trip_id, [0])

    def active_trips(self, day):
        return list(self._active_by_day.get(day, ()))


# ---------- уже существующие тесты route_metrics (без изменений) ----------

@pytest.mark.parametrize(
    "times, expected",
    [
        ([], (0, 600, 300)),
        ([300], (1, 300, 150)),
        ([300, 300], (2, 300, 150)),
        ([-1, 0, 600, 601], (1, 600, 300)),
        ([60, 600], (1, 540, 246)),
    ],
)
def test_edges(times, expected):
    assert astuple(route_metrics(times, 0, 600)) == pytest.approx(expected)


def test_service_day_after_midnight():
    times = [parse_time(t) for t in ("00:15:00", "24:15:00", "24:45:00", "25:00:00")]
    assert astuple(route_metrics(times, 86400, 90000)) == pytest.approx((2, 1800, 675))


@pytest.mark.parametrize(
    "minutes, expected",
    [
        ([5, 15, 25, 35, 45, 55], (6, 600, 275)),
        ([5, 6, 25, 26, 45, 46], (6, 1140, 473)),
        ([5, 10, 15, 45, 50, 55], (6, 1800, 525)),
    ],
)
def test_synthetic(minutes, expected):
    assert astuple(route_metrics([60 * m for m in minutes], 0, 3600)) == pytest.approx(expected)


# ---------- direction_series ----------

def test_direction_series_applies_trip_shifts_and_fixed_anchors():
    trips = {"t1": {"route_id": "R1", "direction_id": "0"}}
    stop_times = {
        "t1": [
            StopTime("S1", 1, parse_time("08:00:00"), parse_time("08:00:00")),
            StopTime("S2", 2, parse_time("08:05:00"), parse_time("08:05:00")),
            StopTime("S3", 3, parse_time("08:10:00"), parse_time("08:10:00")),
        ]
    }
    stops = {"S1": {}, "S2": {}, "S3": {}}
    day = date(2026, 12, 8)
    feed = FakeFeed(trips, stop_times, stops, {day: ["t1"]}, shifts={"t1": [0, 600]})

    series = direction_series(feed, {"d": day}, {"all": (0, 86400)}, {"R1"}, anchors=[("R1", "0", "S2")])

    assert series == {("R1", "0", "S2"): {"d": [parse_time("08:05:00"), parse_time("08:15:00")]}}


def test_direction_series_excludes_terminal_stop():
    # Конечная остановка S_alpha при сортировке идёт раньше S_zeta. Если бы
    # отсечения не было, якорем стал бы S_alpha (неверно).
    trips = {"t1": {"route_id": "R1", "direction_id": "0"}}
    stop_times = {
        "t1": [
            StopTime("S_zeta", 1, parse_time("08:00:00"), parse_time("08:00:00")),
            StopTime("S_alpha", 2, parse_time("08:05:00"), parse_time("08:05:00")),
        ]
    }
    stops = {"S_zeta": {}, "S_alpha": {}}
    day = date(2026, 12, 8)
    feed = FakeFeed(trips, stop_times, stops, {day: ["t1"]})

    result = direction_series(feed, {"d": day}, {"all": (0, 86400)}, {"R1"})

    assert ("R1", "0", "S_zeta") in result
    assert ("R1", "0", "S_alpha") not in result


def test_direction_series_uses_arrival_when_departure_missing():
    # У S1 нет departure_time — событие должно попасть в ряд по arrival_time.
    trips = {"t1": {"route_id": "R1", "direction_id": "0"}}
    stop_times = {
        "t1": [
            StopTime("S1", 1, parse_time("08:00:00"), None),
            StopTime("S2", 2, parse_time("08:05:00"), parse_time("08:05:00")),
        ]
    }
    stops = {"S1": {}, "S2": {}}
    day = date(2026, 12, 8)
    feed = FakeFeed(trips, stop_times, stops, {day: ["t1"]})

    result = direction_series(feed, {"d": day}, {"all": (0, 86400)}, {"R1"})

    series = result[("R1", "0", "S1")]
    assert series["d"] == [parse_time("08:00:00")]


def test_direction_series_anchor_picks_best_coverage():
    # S1 виден только в утреннем окне, S2 — в утреннем и вечернем.
    # Якорь должен быть S2, несмотря на алфавитный порядок.
    trips = {
        "t1": {"route_id": "R1", "direction_id": "0"},
        "t2": {"route_id": "R1", "direction_id": "0"},
    }
    stop_times = {
        "t1": [
            StopTime("S1", 1, parse_time("07:00:00"), parse_time("07:00:00")),
            StopTime("S2", 2, parse_time("07:05:00"), parse_time("07:05:00")),
            StopTime("S3", 3, parse_time("07:10:00"), parse_time("07:10:00")),
        ],
        "t2": [
            StopTime("S2", 1, parse_time("09:05:00"), parse_time("09:05:00")),
            StopTime("S3", 2, parse_time("09:15:00"), parse_time("09:15:00")),
        ],
    }
    stops = {"S1": {}, "S2": {}, "S3": {}}
    day = date(2026, 12, 8)
    feed = FakeFeed(trips, stop_times, stops, {day: ["t1", "t2"]})
    windows = {
        "morning": (parse_time("06:00:00"), parse_time("08:00:00")),
        "evening": (parse_time("08:30:00"), parse_time("10:00:00")),
    }

    result = direction_series(feed, {"d": day}, windows, {"R1"})

    assert ("R1", "0", "S2") in result
    assert ("R1", "0", "S1") not in result


def test_direction_series_missing_directions():
    trips = {"t1": {"route_id": "R1", "direction_id": "0"}}
    stop_times = {
        "t1": [
            StopTime("S1", 1, parse_time("08:00:00"), parse_time("08:00:00")),
            StopTime("S2", 2, parse_time("08:05:00"), parse_time("08:05:00")),
        ]
    }
    stops = {"S1": {}, "S2": {}}
    day = date(2026, 12, 8)
    feed = FakeFeed(trips, stop_times, stops, {day: ["t1"]})

    with pytest.raises(ValueError, match=r"direction_id 0/1"):
        direction_series(feed, {"d": day}, {"all": (0, 86400)}, {"R1", "R2"})


def test_direction_series_aggregates_per_day():
    # Будний день активен, выходной — пуст: ряд по дням не смешивается.
    trips = {"t1": {"route_id": "R1", "direction_id": "0"}}
    stop_times = {
        "t1": [
            StopTime("S1", 1, parse_time("08:00:00"), parse_time("08:00:00")),
            StopTime("S2", 2, parse_time("08:05:00"), parse_time("08:05:00")),
        ]
    }
    stops = {"S1": {}, "S2": {}}
    weekday = date(2026, 12, 8)
    weekend = date(2026, 12, 12)
    feed = FakeFeed(trips, stop_times, stops, {weekday: ["t1"], weekend: []})

    result = direction_series(
        feed,
        {"weekday": weekday, "weekend": weekend},
        {"all": (0, 86400)},
        {"R1"},
    )

    series = result[("R1", "0", "S1")]
    assert series["weekday"] == [parse_time("08:00:00")]
    assert series["weekend"] == []


def test_route_window_rows_cover_days_windows_and_metrics(tmp_path):
    trips = {"t1": {"route_id": "R1", "direction_id": "0"}}
    stop_times = {
        "t1": [
            StopTime("S1", 1, parse_time("07:00:00"), parse_time("07:00:00")),
            StopTime("S2", 2, parse_time("08:00:00"), parse_time("08:00:00")),
        ]
    }
    stops = {"S1": {}, "S2": {}}
    weekday = date(2026, 12, 8)
    weekend = date(2026, 12, 12)
    feed = FakeFeed(trips, stop_times, stops, {weekday: ["t1"], weekend: ["t1"]})
    rows = route_window_rows(
        feed,
        {"weekday": weekday, "weekend": weekend},
        {"morning": (7 * 3600, 9 * 3600), "midday": (11 * 3600, 15 * 3600)},
        {"R1"},
    )

    assert len(rows) == 4
    assert {row.day_type for row in rows} == {"weekday", "weekend"}
    assert {row.window for row in rows} == {"morning", "midday"}
    assert all(row.departures == (1 if row.window == "morning" else 0) for row in rows)
