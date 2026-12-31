from rq.journey import JourneyPlanner, journey
from rq.journey_study import JourneyPair, Study, graph_rows, load_study_feed, named_stop_restrictions

from journey_fixtures import DAY, make_feed


def test_archived_stop_labels_prevent_boarding_and_alighting(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("in", [("O", "08:00:00"), ("X", "08:10:00"), ("Z", "08:20:00")]),
        ("out", [("X", "08:15:00"), ("D", "08:25:00")]),
    ])
    feed.stops["X"]["stop_name"] = "Оборотная площадка (посадки/высадки нет)"
    feed.stops["O"]["stop_name"] = "Начальная, посадка"
    feed.stops["D"]["stop_name"] = "Конечная, высадка"
    no_pickup, no_drop_off = named_stop_restrictions(feed)
    assert no_pickup == {"X", "D"}
    assert no_drop_off == {"X", "O"}
    planner = JourneyPlanner(feed, DAY, pickup_excluded=no_pickup, drop_off_excluded=no_drop_off)
    assert journey(planner, "O", "D", 8 * 3600, 300) is None
    assert journey(planner, "O", "Z", 8 * 3600, 300).duration_s == 20 * 60


def test_study_loads_available_clean_feed_with_strict_calendar(tmp_path):
    path = tmp_path / "clean"
    make_feed(path, [("out", [("O", "08:00:00"), ("D", "08:25:00")])])
    feed, policy, mode = load_study_feed(path)
    assert (policy, mode) == ("clean", "spec")
    assert set(feed.trips) == {"out"}


def test_graph_candidates_depend_on_walk_radius(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("in", [("O", "08:00:00"), ("X", "08:10:00")]),
        ("out", [("Y", "08:20:00"), ("D", "08:30:00")]),
    ])
    for stop in feed.stops.values():
        stop["district"] = "Выборгский район"
    pair = JourneyPair("od", "O → D", "O", "D", "Выборгский", "Выборгский")
    for radius, expected in [(100, 0), (150, 1)]:
        study = Study((("weekday", DAY),), (pair,), {}, range(0), 300, radius, 1.25)
        row, = graph_rows(feed, study)
        assert row[-2:] == (0, expected)
