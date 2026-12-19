import pytest

from rq.journey import JourneyPlanner
from rq.journey_examples import sample_connection
from rq.journey_metrics import TravelTimeStats, departure_times, travel_time_s, travel_time_stats

from journey_fixtures import DAY, make_feed


def test_equal_departures_and_edges_of_a_window(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("slower", [("O", "08:10:00"), ("D", "08:30:00")]),
        ("faster", [("O", "08:10:00"), ("D", "08:25:00")]),
    ])
    planner = JourneyPlanner(feed, DAY)
    direct, _ = planner.profiles("O", "D", 300)
    times = departure_times(8 * 3600, 8 * 3600 + 20 * 60, 10 * 60)
    assert [travel_time_s(direct, t) for t in times] == [25 * 60, 15 * 60]
    assert travel_time_s(direct, 8 * 3600 + 10 * 60 + 1) is None


def test_metrics_on_empty_schedule_one_ride_and_nearest_rank(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("single", [("O", "08:00:00"), ("D", "08:25:00")]),
    ])
    direct, transfer = JourneyPlanner(feed, DAY).profiles("O", "D", 300)
    times = departure_times(8 * 3600, 8 * 3600 + 60, 30)
    assert travel_time_stats(travel_time_s(direct, t) for t in times) == TravelTimeStats(2, 1, 1500, 1500)
    assert travel_time_stats(travel_time_s(transfer, t) for t in times) == TravelTimeStats(2, 0, None, None)
    assert travel_time_stats([]) == TravelTimeStats(0, 0, None, None)
    assert travel_time_stats(range(1, 11)) == TravelTimeStats(10, 10, 5.5, 9)
    with pytest.raises(ValueError):
        departure_times(60, 60, 60)
    with pytest.raises(ValueError):
        departure_times(0, 60, 0)


@pytest.mark.parametrize(("shift", "expected"), [
    # Посадка на 5-й минуте после прибытия первого рейса.
    (0, (35, 25, 35, 25)),
    # Отправление второй линии на минуту раньше приводит к пропуску пересадки.
    (-1, (54, 44, 54, 44)),
])
def test_coordinated_and_missed_connection_scenario(tmp_path, shift, expected):
    durations = sample_connection(tmp_path / "example", shift)
    assert durations == [minutes * 60 for minutes in expected]
    assert travel_time_stats(durations) == TravelTimeStats(4, 4, sum(expected) * 15, max(expected) * 60)


def test_travel_time_after_midnight(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("night", [("X", "24:15:00"), ("Z", "24:20:00")]),
    ])
    direct, _ = JourneyPlanner(feed, DAY).profiles("X", "Z", 300)
    assert travel_time_s(direct, 24 * 3600 + 15 * 60) == 5 * 60
