import datetime as dt

import pytest

from rq import Policy, load_feed
from rq.gtfs_tools import parse_time
from rq.policy import FREQUENCIES_MODES
from rq.policy_compare import Objects, compare_policies, load_objects, table_columns, table_rows

from conftest import SAMPLE_FEED

DAY = dt.date(2026, 11, 16)


def test_expand_policy_raises_trips_and_lowers_wait():
    objects = Objects({"weekday": DAY}, {"peak": (parse_time("07:00:00"), parse_time("10:00:00"))}, ("R3",))
    feeds = {name: load_feed(Policy(name), SAMPLE_FEED) for name in FREQUENCIES_MODES}

    (row,) = compare_policies(feeds, objects)

    assert (row.route_id, row.direction_id, row.stop_id) == ("R3", "0", "S3")
    assert row.trips == {"keep_trips": 1, "expand_frequencies": 53}
    # Одно отправление в 07:00: W = 10800² / (2 · 10800). После размножения 23 отправления
    # с шагом 480 с, края 0 и 240 с: (22 · 480² + 240²) / (2 · 10800).
    assert row.wait_s["keep_trips"] == pytest.approx(5400)
    assert row.wait_s["expand_frequencies"] == pytest.approx(237.3333333)
    assert table_rows([row])[0][7:] == [1, 53, row.wait_s["keep_trips"], row.wait_s["expand_frequencies"]]
    assert len(table_columns()) == len(table_rows([row])[0])


def test_route_without_frequencies_is_identical_under_both_policies():
    objects = Objects({"weekday": DAY}, {"peak": (parse_time("06:00:00"), parse_time("12:00:00"))}, ("R1",))
    feeds = {name: load_feed(Policy(name), SAMPLE_FEED) for name in FREQUENCIES_MODES}

    rows = compare_policies(feeds, objects)

    assert rows
    for row in rows:
        assert row.trips["keep_trips"] == row.trips["expand_frequencies"]
        assert row.wait_s["keep_trips"] == row.wait_s["expand_frequencies"]


def test_load_objects_reads_config():
    objects = load_objects()

    assert set(objects.days) == {"weekday", "weekend"}
    assert objects.routes and all(isinstance(route, str) for route in objects.routes)
    assert all(start < end for start, end in objects.windows.values())
