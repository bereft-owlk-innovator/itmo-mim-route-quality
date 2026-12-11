from rq.journey import JourneyPlanner, journey

from journey_fixtures import DAY, make_feed


def test_direct_trip_can_arrive_earlier_even_if_it_leaves_later(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("slow", [("O", "08:00:00"), ("D", "08:40:00")]),
        ("fast", [("O", "08:05:00"), ("D", "08:25:00")]),
        ("inactive", [("O", "08:00:00"), ("D", "08:01:00")]),
    ], inactive=("inactive",))
    result = journey(feed, "O", "D", 8 * 3600, 300, max_transfers=0, day=DAY)
    assert [leg.trip_id for leg in result.legs] == ["fast"]
    assert result.duration_s == 25 * 60
    planner = JourneyPlanner(feed, DAY)
    assert journey(planner, "D", "O", 8 * 3600, 300) is None
    assert journey(planner, "O", "O", 8 * 3600, 300).duration_s == 0


def test_transfer_accounts_for_walking_slack_and_a_missed_departure(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("in", [("O", "08:00:00"), ("X", "08:10:00")]),
        ("too_early", [("Y", "08:16:00"), ("D", "08:20:00")]),
        ("out", [("Y", "08:17:00"), ("D", "08:25:00")]),
    ])
    planner = JourneyPlanner(feed, DAY)
    trip = journey(planner, "O", "D", 8 * 3600, 300)
    assert [leg.trip_id for leg in trip.legs] == ["in", "out"]
    assert 85 <= trip.transfer_walk_s[0] <= 95
    assert trip.duration_s == 25 * 60
    assert journey(planner, "O", "D", 8 * 3600 + 1, 300) is None
    assert journey(planner, "O", "D", 8 * 3600, 300, max_transfers=0) is None

    no_walk = JourneyPlanner(feed, DAY, walk_radius_m=0)
    assert journey(no_walk, "O", "D", 8 * 3600, 300) is None


def test_transfer_rules_are_directional_specific_and_use_gtfs_minimum(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("in", [("O", "08:00:00"), ("X", "08:10:00")]),
        ("blocked", [("Y", "08:15:00"), ("D", "08:20:00")]),
        ("specific", [("Y", "08:18:00"), ("D", "08:21:00")]),
    ], parent={"Y": "Z"}, transfers=[
        ("X", "Z", "3", None, None, None, None, None),
        ("X", "Y", "2", 480, None, "specific", "in", None),
        ("Y", "X", "3", None, None, None, None, None),
    ])
    planner = JourneyPlanner(feed, DAY, walk_radius_m=0)
    trip = journey(planner, "O", "D", 8 * 3600, 300)
    assert [leg.trip_id for leg in trip.legs] == ["in", "specific"]
    assert trip.duration_s == 21 * 60
    assert journey(planner, "O", "D", 8 * 3600, 420) is None


def test_regular_boarding_and_monotone_time_are_required(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("cannot_board", [("O", "08:02:00"), ("D", "08:10:00")]),
        ("cannot_alight", [("O", "08:02:00"), ("D", "08:11:00")]),
        ("nonmonotone", [("O", "08:02:00"), ("X", "08:12:00"), ("D", "08:05:00")]),
        ("valid", [("O", "08:05:00"), ("D", "08:25:00")]),
    ], restrictions={("cannot_board", "O"): ("1", ""), ("cannot_alight", "D"): ("", "1")})
    planner = JourneyPlanner(feed, DAY)
    assert journey(planner, "O", "D", 8 * 3600, 300).legs[0].trip_id == "valid"


def test_midnight_and_more_than_one_transfer(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("in", [("O", "23:58:00"), ("X", "24:10:00")]),
        ("middle", [("X", "24:15:00"), ("Z", "24:20:00")]),
        ("out", [("Z", "24:25:00"), ("D", "24:30:00")]),
    ])
    planner = JourneyPlanner(feed, DAY)
    assert journey(planner, "O", "D", 23 * 3600 + 58 * 60, 300) is None
    trip = journey(planner, "O", "D", 23 * 3600 + 58 * 60, 300, max_transfers=2)
    assert [leg.trip_id for leg in trip.legs] == ["in", "middle", "out"]
    assert trip.arrive_s == 24 * 3600 + 30 * 60
    assert trip.duration_s == 32 * 60
    middle, _ = planner.profiles("X", "Z", 300)
    assert middle.at(24 * 3600 + 15 * 60).duration_s == 5 * 60


def test_exact_transfer_can_stay_aboard_past_destination(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("direct_then_onward", [("O", "08:00:00"), ("D", "08:01:00"), ("X", "08:02:00")]),
        ("back_to_dest", [("X", "08:03:00"), ("D", "08:04:00")]),
    ])
    planner = JourneyPlanner(feed, DAY, walk_radius_m=0)
    start = 8 * 3600
    direct, transfer = planner.profiles("O", "D", 60)
    assert direct.at(start).duration_s == 60
    assert transfer.at(start).duration_s == 240
    assert journey(planner, "O", "D", start, 60).duration_s == 60


def test_alighting_at_destination_finishes_the_journey(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("direct", [("O", "08:00:00"), ("D", "08:01:00")]),
        ("away", [("D", "08:02:00"), ("X", "08:03:00")]),
        ("back", [("X", "08:04:00"), ("D", "08:05:00")]),
    ])
    planner = JourneyPlanner(feed, DAY, walk_radius_m=0)
    _, _, two_transfers = planner.profiles("O", "D", 60, max_transfers=2)
    assert two_transfers.at(8 * 3600) is None
