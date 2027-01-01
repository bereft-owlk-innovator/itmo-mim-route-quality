import csv
from types import SimpleNamespace

from rq import DEFAULT_POLICY, load_feed
from rq.gtfs_tools import StopTime
from rq.qa.problems import write_problems
from rq.qa.stop_times import check_stop_times


def _checks(feed):
    return {p.problem_id.removeprefix("stop_times_"): p for p in check_stop_times(feed)}


def _counts(problem):
    return problem.records, problem.trips, problem.routes


def _feed(rows):
    trips = {tid: {"route_id": "R", "direction_id": "0", "service_id": "WD"} for tid in rows}
    return SimpleNamespace(trips=trips, stop_times=rows)


def _run(time, stop="A"):
    return [StopTime(stop, 0, time, time), StopTime("B", 1, time + 300, time + 300)]


def test_groups_count_affected_rows_once_and_choose_a_real_pair(tmp_path):
    feed = _feed({
        "D": _run(60), "B": _run(0), "C": _run(0), "A": _run(0),
        "E": _run(61), "F": _run(122),
    })
    problems = _checks(feed)
    # A, B, C совпадают, D близок к каждому из них и к E. До F ещё 61 с.
    assert _counts(problems["duplicate_trip"]) == (3, 3, 1)
    assert _counts(problems["duplicate_departure"]) == (3, 3, 1)
    assert _counts(problems["near_departure"]) == (5, 5, 1)
    assert problems["duplicate_departure"].example_trip_ids == ("A", "B")
    assert problems["near_departure"].example_trip_ids == ("A", "D")

    out = write_problems(problems.values(), tmp_path / "qa.csv")
    with out.open(encoding="utf-8", newline="") as stream:
        rows = {r["problem_id"]: r for r in csv.DictReader(stream)}
    assert rows["stop_times_near_departure"]["example_trip_ids"] == "A;D"
    assert rows["stop_times_sequence_gap"]["example_trip_ids"] == ""
    assert rows["stop_times_duplicate_trip"]["unit"] == "trip row"


def test_scope_terminals_missing_departures_and_revisits():
    feed = _feed({
        "base": _run(600), "other_route": _run(600), "other_service": _run(600),
        "other_direction": _run(600), "other_stop": _run(600, "X"),
        "last": [StopTime("A", 0, 600, 600)],
        "no_dep": [StopTime("A", 0, 600, None), StopTime("Y", 1, 900, 900)],
        "loop": [StopTime("C", 1, 0, 0), StopTime("C", 2, 60, 60), StopTime("B", 3, 900, 900)],
        "empty": [], "also_empty": [],
    })
    feed.trips["other_route"]["route_id"] = "R2"
    feed.trips["other_service"]["service_id"] = "WE"
    feed.trips["other_direction"]["direction_id"] = "1"
    found = _checks(feed)
    assert [key for key, p in found.items() if p.records] == ["departure_missing"]
    assert found["departure_missing"].example_trip_ids == ("no_dep",)


def test_partial_coincidences_on_two_routes_do_not_make_full_duplicates():
    feed = _feed({
        "a": _run(300), "b": _run(300), "c": _run(300), "d": _run(300),
    })
    for tid in ("c", "d"):
        feed.trips[tid]["route_id"] = "R2"
    for tid in ("b", "d"):
        feed.stop_times[tid][1] = StopTime("B", 1, 620, 620)
    for rows in feed.stop_times.values():
        rows.insert(1, StopTime("M", 1, 400, 400))
        rows[-1] = rows[-1]._replace(seq=2)
    found = _checks(feed)
    assert _counts(found["duplicate_departure"]) == (8, 4, 2)
    assert found["duplicate_trip"].records == 0


def test_sequence_gaps_and_repeats_on_unsorted_file(tmp_path):
    (tmp_path / "stops.txt").write_text("stop_id\nA\nB\nC\n", encoding="utf-8")
    (tmp_path / "routes.txt").write_text("route_id\nR\n", encoding="utf-8")
    (tmp_path / "trips.txt").write_text(
        "route_id,service_id,trip_id\nR,WD,gap_demo\nR,WD,repeat_demo\n", encoding="utf-8"
    )
    (tmp_path / "stop_times.txt").write_text(
        "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "gap_demo,25:00:00,25:00:00,C,10\n"
        "gap_demo,23:59:00,24:00:00,A,7\n"
        "gap_demo,24:00:00,24:00:00,B,8\n"
        "repeat_demo,01:00:00,01:00:00,A,0\n"
        "repeat_demo,01:01:00,01:01:00,B,1\n"
        "repeat_demo,01:02:00,01:02:00,C,1\n"
        "repeat_demo,01:02:00,01:02:00,C,1\n", encoding="utf-8"
    )
    found = _checks(load_feed(DEFAULT_POLICY, tmp_path))
    assert _counts(found["sequence_gap"]) == (1, 1, 1)
    assert _counts(found["sequence_duplicate"]) == (3, 1, 1)
    assert found["sequence_gap"].example_trip_ids == ("gap_demo",)
    assert found["sequence_duplicate"].example_trip_ids == ("repeat_demo",)
    assert found["non_monotone"].records == 0


def test_time_decreases_across_stops_within_a_stop_and_across_blanks():
    feed = _feed({
        "time_demo": [StopTime("A", 0, 100, 120), StopTime("B", 1, 110, 90),
                      StopTime("C", 2, 140, 130)],
        "blank_demo": [StopTime("A", 0, 400, None), StopTime("B", 1, None, None),
                       StopTime("C", 2, None, 390)],
    })
    found = _checks(feed)
    assert _counts(found["non_monotone"]) == (3, 2, 1)
    assert _counts(found["arrival_missing"]) == (2, 1, 1)
    assert _counts(found["departure_missing"]) == (2, 1, 1)
    assert found["arrival_missing"].example_trip_ids == ("blank_demo",)
    assert found["departure_missing"].example_trip_ids == ("blank_demo",)


def test_orphans_count_as_rows_only_and_equal_times_are_valid():
    feed = _feed({"good": _run(86400), "ghost": [StopTime("A", 0, 86400, 86400),
                                                 StopTime("C", 1, None, 86400)]})
    del feed.trips["ghost"]
    found = _checks(feed)
    assert _counts(found["arrival_missing"]) == (1, 0, 0)
    assert not found["arrival_missing"].example_trip_ids
    assert not any(p.records for name, p in found.items() if name != "arrival_missing")
