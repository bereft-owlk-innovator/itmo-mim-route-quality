import datetime as dt

from rq.journey import Journey, Ride
from rq.sensitivity import (
    SLACK_VALUES_S,
    JourneyPair,
    _median_duration,
    sensitivity_rows,
)
from rq.synthetic import make_regular_feed
from journey_fixtures import make_feed


def test_sensitivity_exports_three_slack_values_and_pair_names(tmp_path):
    assert SLACK_VALUES_S == (180, 300, 420)

    pair = JourneyPair("test_pair", "O", "D")
    assert pair.pair_id == "test_pair"


def test_sensitivity_returns_one_row_per_slack(tmp_path):
    feed = make_regular_feed(tmp_path / "feed")
    rows = sensitivity_rows(
        feed,
        (JourneyPair("regular", "O", "D"),),
        dt.date(2026, 12, 8),
        start_s=0,
        end_s=3600,
    )
    assert [row.slack_s for row in rows] == [180, 300, 420]
    assert all(row.pair_id == "regular" for row in rows)
    assert all(row.best_variant == "direct" for row in rows)


def test_median_duration_preserves_fractional_values():
    journeys = [
        Journey(0, (Ride("A", "RA", "O", "D", 0, 60),)),
        Journey(0, (Ride("B", "RB", "O", "D", 0, 61),)),
    ]

    assert _median_duration(journeys) == 60.5


def test_sensitivity_tracks_transfer_availability_and_winner_change(tmp_path):
    feed = make_feed(tmp_path / "transfer_threshold", [
        ("in", [("O", "08:00:00"), ("X", "08:10:00")]),
        ("out", [("X", "08:16:00"), ("D", "08:25:00")]),
    ], transfers=[
        ("X", "X", "2", 300, None, None, None, None),
    ])
    rows = sensitivity_rows(
        feed,
        (JourneyPair("threshold", "O", "D"),),
        dt.date(2026, 12, 8),
        start_s=8 * 3600,
        end_s=8 * 3600 + 1,
    )

    assert [row.slack_s for row in rows] == [180, 300, 420]
    assert [row.direct_available for row in rows] == [0, 0, 0]
    assert [row.transfer_available for row in rows] == [1, 1, 0]
    assert [row.transfer_median_s for row in rows] == [1500, 1500, None]
    assert [row.best_variant for row in rows] == ["transfer", "transfer", "none"]
    assert [row.change_from_previous for row in rows] == [
        "unchanged",
        "unchanged",
        "transfer->none",
    ]
