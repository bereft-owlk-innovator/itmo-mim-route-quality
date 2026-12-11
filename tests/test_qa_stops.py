from types import SimpleNamespace

from rq.qa.stops import check_stops, check_stop_coordinates


def make_feed(stops, trips=None, stop_times=None):
    return SimpleNamespace(
        stops=stops,
        trips=trips or {},
        stop_times=stop_times or {},
    )


def test_stop_name_missing():
    feed = make_feed(
        stops={
            "S1": {"stop_name": "Невский проспект", "location_type": "0"},
            "S2": {"stop_name": "", "location_type": "0"},
            "S3": {"stop_name": "   ", "location_type": "1"},
            "S4": {"stop_name": "", "location_type": "3"},
        },
        trips={
            "T1": {"route_id": "R1"},
            "T2": {"route_id": "R2"},
        },
        stop_times={
            "T1": [
                SimpleNamespace(stop_id="S1"),
                SimpleNamespace(stop_id="S2"),
            ],
            "T2": [
                SimpleNamespace(stop_id="S3"),
            ],
        },
    )

    problem = check_stops(feed)[0]

    assert problem.records == 2
    assert problem.trips == 2
    assert problem.routes == 2


def test_stop_name_optional_for_location_type_3():
    feed = make_feed(
        stops={
            "S1": {"stop_name": "", "location_type": "3"},
        }
    )

    problem = check_stops(feed)[0]

    assert problem.records == 0


def test_stop_coordinates_invalid():
    feed = make_feed(
        stops={
            "S1": {"stop_lat": "59.9", "stop_lon": "30.3"},
            "S2": {"stop_lat": "999", "stop_lon": "30.3"},
            "S3": {"stop_lat": "", "stop_lon": "30.3"},
            "S4": {"stop_lat": "nan", "stop_lon": "30.3"},
        }
    )

    problems = check_stop_coordinates(feed)

    invalid = next(
        p for p in problems
        if p.problem_id == "stop_coordinates_invalid"
    )

    assert invalid.records == 3


def test_stop_coordinates_outside_spb():
    feed = make_feed(
        stops={
            "S1": {"stop_lat": "59.9", "stop_lon": "30.3"},
            "S2": {"stop_lat": "55.7", "stop_lon": "37.6"},
        }
    )

    problems = check_stop_coordinates(feed)

    outside = next(
        p for p in problems
        if p.problem_id == "stop_coordinates_outside_spb"
    )

    assert outside.records == 1
