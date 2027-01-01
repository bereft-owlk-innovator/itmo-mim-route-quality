import datetime as dt
import shutil

from rq import DEFAULT_POLICY, load_feed
from rq.gtfs_tools import Feed
from rq.qa.frequencies import check_frequencies, compare_route_days

from conftest import SAMPLE_FEED


def test_frequency_counts_match_loader_on_valid_windows():
    feed = load_feed(DEFAULT_POLICY, SAMPLE_FEED)
    day = dt.date(2026, 11, 16)
    comparisons = {row.route_id: row for row in compare_route_days(feed, (day,))}
    expanded_feed = Feed(SAMPLE_FEED)
    assert comparisons["R3"].trips_without_expansion == 1
    assert comparisons["R3"].trips_with_expansion == len(expanded_feed.trip_shifts("R3_tpl")) == 53
    assert comparisons["R1"].trips_with_expansion == comparisons["R1"].trips_without_expansion
    checks = {p.problem_id: p.records for p in check_frequencies(feed)}
    assert checks["frequencies_overlapping_windows"] == 0
    assert checks["frequencies_exact_times_empty"] == 2


def test_frequency_checks_count_affected_rows_and_survive_bad_input(tmp_path):
    path = tmp_path / "feed"
    shutil.copytree(SAMPLE_FEED, path)
    (path / "frequencies.txt").write_text(
        "trip_id,start_time,end_time,headway_secs,exact_times\n"
        "R1_1,24:00:00,24:10:00,300,0\n"
        "R1_1,24:00:00,24:10:00,300,0\n"
        "R1_1,24:10:00,24:20:00,300,1\n"
        "R1_2,24:00:00,24:10:00,300,\n"
        "R1_3,24:60:00,25:10:00,abc,2\n"
        "R1_4,25:00:00,25:10:00,abc,\n"
        "R1_5,25:00:00,25:10:00,0,\n"
        "R99,25:00:00,25:00:05,10,\n"
        "R1_6,25:00:00,25:10:00,300,0,extra\n",
        encoding="utf-8",
    )
    feed = load_feed(DEFAULT_POLICY, path)
    checks = {p.problem_id.removeprefix("frequencies_"): (p.records, p.trips, p.routes)
              for p in check_frequencies(feed)}
    assert checks["duplicate_rows"] == checks["duplicate_keys"] == checks["overlapping_windows"] == (2, 1, 1)
    assert checks["shared_windows"] == (3, 2, 1)
    assert checks["invalid_window"] == (4, 4, 1)
    assert checks["exact_times_invalid"] == checks["exact_end_on_grid"] == (1, 1, 1)
    assert checks["trip_undefined"] == checks["unusual_headway"] == (1, 0, 0)
    weekday, saturday = dt.date(2026, 11, 16), dt.date(2026, 11, 21)
    rows = {(row.date, row.route_id): row for row in compare_route_days(feed, (weekday, saturday))}
    assert rows[weekday, "R1"].trips_with_expansion == rows[weekday, "R1"].trips_without_expansion + 2
    assert rows[saturday, "R1"].trips_with_expansion == rows[saturday, "R1"].trips_without_expansion


def test_feed_without_frequencies_counts_each_active_trip_once(tmp_path):
    path = tmp_path / "feed"
    shutil.copytree(SAMPLE_FEED, path)
    (path / "frequencies.txt").unlink()
    feed = load_feed(DEFAULT_POLICY, path)
    assert all(p.records == 0 for p in check_frequencies(feed))
    rows = compare_route_days(feed, (dt.date(2026, 11, 16),))
    assert all(row.trips_with_expansion == row.trips_without_expansion for row in rows)


def test_shared_example_comes_from_one_window(tmp_path):
    path = tmp_path / "feed"
    shutil.copytree(SAMPLE_FEED, path)
    (path / "frequencies.txt").write_text(
        "trip_id,start_time,end_time,headway_secs,exact_times\n"
        "R1_1,06:00:00,07:00:00,300,0\n"
        "R1_2,07:00:00,08:00:00,300,0\n"
        "R1_3,06:00:00,07:00:00,300,0\n"
        "R1_4,07:00:00,08:00:00,300,0\n",
        encoding="utf-8",
    )
    problems = check_frequencies(load_feed(DEFAULT_POLICY, path))
    shared = next(p for p in problems if p.problem_id == "frequencies_shared_windows")
    assert shared.records == shared.trips == 4
    assert shared.example_trip_ids == ("R1_1", "R1_3")
