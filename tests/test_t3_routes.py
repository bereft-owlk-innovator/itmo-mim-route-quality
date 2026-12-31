"""Проверки таблицы и рисунка раздела 5 на малом расписании."""
import csv

import pytest

from journey_fixtures import make_feed
from rq.objects import load_objects, selected_windows
from rq.route_figures import plot_route_metrics
from rq.route_study import service_days, write_route_table


@pytest.fixture
def study(tmp_path):
    cfg = load_objects()
    feed = make_feed(tmp_path / "feed", [
        (rid, [("O", "07:00:00"), ("D", "07:15:00")]) for rid in cfg["district_routes"]
    ])
    feed.stops["O"]["district"] = cfg["districts"][0]
    for trip in feed.trips.values():
        trip["direction_id"] = "0"
    return feed, cfg


def test_two_days_keep_empty_windows_and_filter_districts(study, tmp_path):
    feed, cfg = study
    feed.calendar_dates["DAY"]["20261212"] = "1"
    path = write_route_table(feed, cfg, tmp_path / "table.csv")
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(cfg["district_routes"]) * 2 * 2
    assert {r["route_id"] for r in rows} == set(cfg["district_routes"])
    assert {r["day_type"] for r in rows} == {"weekday", "weekend"}
    for row in rows:
        assert row["stop_id"] == "O"
        if row["window"] == "morning_peak":
            assert row["departures"] == "1"
            assert float(row["departures_per_hour"]) == pytest.approx(1 / 3)
        else:
            assert row["departures"] == "0"
            assert int(row["max_gap_s"]) == 14400
            assert float(row["truncated_wait_s"]) == 7200
    feed.stops["O"]["district"] = "Другой район"
    with pytest.raises(ValueError, match="вне районов"):
        write_route_table(feed, cfg, tmp_path / "other.csv")


def test_no_service_on_weekend_does_not_create_false_values(study, tmp_path):
    feed, cfg = study
    with pytest.warns(UserWarning, match="выходной"):
        path = write_route_table(feed, cfg, tmp_path / "table.csv")
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(cfg["district_routes"]) * 2
    assert {row["day_type"] for row in rows} == {"weekday"}
    plot = plot_route_metrics(path, selected_windows(cfg), tmp_path / "plot.png")
    assert plot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    del cfg["days"]["weekend"]
    assert list(service_days(feed, cfg)) == ["weekday"]
    feed.calendar_dates.clear()
    with pytest.raises(ValueError, match="будний"):
        service_days(feed, cfg)
