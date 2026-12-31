import datetime as dt

from rq.synthetic import (
    gap_schedule,
    make_aligned_transfer_feed,
    make_gap_feed,
    make_misaligned_transfer_feed,
    make_paired_feed,
    make_regular_feed,
    make_synthetic_feed,
    make_train_feed,
    paired_schedule,
    regular_schedule,
    train_schedule,
)


def test_route_schedule_generators_cover_expected_times():
    assert regular_schedule() == tuple(minute * 60 for minute in (5, 15, 25, 35, 45, 55))
    assert paired_schedule() == tuple(minute * 60 for minute in (5, 6, 25, 26, 45, 46))
    assert gap_schedule() == tuple(minute * 60 for minute in (5, 10, 15, 45, 50, 55))
    assert train_schedule() == tuple(minute * 60 for minute in (5, 6, 7, 25, 26, 27, 45, 46, 47))


def test_make_route_feeds_have_expected_trips(tmp_path):
    for name, builder in (
        ("regular", make_regular_feed),
        ("pairs", make_paired_feed),
        ("gap", make_gap_feed),
        ("train", make_train_feed),
    ):
        feed = builder(tmp_path / name)
        assert len(feed.trips) == (6 if name != "train" else 9)
        assert set(feed.routes) == {"R1"}
        assert all(trip["direction_id"] == "0" for trip in feed.trips.values())
        assert len(feed.active_trips(dt.date(2026, 12, 8))) == (6 if name != "train" else 9)
        assert len(feed.active_trips(dt.date(2026, 12, 12))) == (6 if name != "train" else 9)


def test_make_synthetic_feed_dispatches_all_scenarios(tmp_path):
    for scenario in ("regular", "pairs", "gap", "train", "aligned_transfer", "misaligned_transfer"):
        feed = make_synthetic_feed(tmp_path / scenario, scenario)
        assert feed.trips


def test_transfer_feeds_are_directionally_specific(tmp_path):
    aligned = make_aligned_transfer_feed(tmp_path / "aligned")
    misaligned = make_misaligned_transfer_feed(tmp_path / "misaligned")

    assert aligned.transfer_rows[0]["min_transfer_time"] == "120"
    assert misaligned.transfer_rows[0]["min_transfer_time"] == "420"
    assert aligned.transfer_rows[0]["from_trip_id"] == "A"


def test_reused_feed_directory_drops_old_transfers(tmp_path):
    make_aligned_transfer_feed(tmp_path)
    assert (tmp_path / "transfers.txt").exists()

    make_regular_feed(tmp_path)
    assert not (tmp_path / "transfers.txt").exists()


def test_route_feed_accepts_custom_service_dates(tmp_path):
    feed = make_regular_feed(
        tmp_path,
        service_dates=(dt.date(2026, 12, 9),),
    )

    assert feed.active_trips(dt.date(2026, 12, 9))
    assert not feed.active_trips(dt.date(2026, 12, 8))
