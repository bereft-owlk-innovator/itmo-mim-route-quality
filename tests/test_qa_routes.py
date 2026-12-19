from types import SimpleNamespace

from rq.qa.routes import check_routes


def make_feed(trips, routes):
    return SimpleNamespace(
        trips=trips,
        routes=routes,
    )


def test_direction_id_valid():
    feed = make_feed(
        trips={
            "T1": {"route_id": "R1", "direction_id": "0"},
            "T2": {"route_id": "R1", "direction_id": "1"},
        },
        routes={
            "R1": {"route_type": "3"},
        },
    )

    problems = check_routes(feed)

    invalid = next(
        p for p in problems
        if p.problem_id == "trip_direction_invalid"
    )

    assert invalid.records == 0
    assert invalid.trips == 0
    assert invalid.routes == 0


def test_direction_id_invalid():
    feed = make_feed(
        trips={
            "T1": {"route_id": "R1", "direction_id": "0"},
            "T2": {"route_id": "R1", "direction_id": "2"},
            "T3": {"route_id": "R2", "direction_id": "3"},
        },
        routes={
            "R1": {"route_type": "3"},
            "R2": {"route_type": "1"},
        },
    )

    problems = check_routes(feed)

    invalid = next(
        p for p in problems
        if p.problem_id == "trip_direction_invalid"
    )

    assert invalid.records == 2
    assert invalid.trips == 2
    assert invalid.routes == 2


def test_direction_id_missing():
    feed = make_feed(
        trips={
            "T1": {"route_id": "R1", "direction_id": ""},
            "T2": {"route_id": "R1", "direction_id": "0"},
            "T3": {"route_id": "R2", "direction_id": None},
        },
        routes={
            "R1": {"route_type": "3"},
            "R2": {"route_type": "1"},
        },
    )

    problems = check_routes(feed)

    missing = next(
        p for p in problems
        if p.problem_id == "trip_direction_missing"
    )

    assert missing.records == 2
    assert missing.trips == 2
    assert missing.routes == 2


def test_route_type_invalid():
    feed = make_feed(
        trips={
            "T1": {"route_id": "R1", "direction_id": "0"},
            "T2": {"route_id": "R2", "direction_id": "1"},
            "T3": {"route_id": "R2", "direction_id": "0"},
        },
        routes={
            "R1": {"route_type": "3"},
            "R2": {"route_type": "999"},
        },
    )

    problems = check_routes(feed)

    invalid = next(
        p for p in problems
        if p.problem_id == "route_type_invalid"
    )

    assert invalid.records == 1
    assert invalid.trips == 2
    assert invalid.routes == 1
