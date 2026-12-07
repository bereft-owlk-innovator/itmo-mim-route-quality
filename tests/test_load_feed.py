import pytest

from rq import DEFAULT_POLICY, Policy, load_feed
from rq.tables import write_csv

from conftest import SAMPLE_FEED


def test_load_feed_does_not_multiply_trips():
    feed = load_feed(DEFAULT_POLICY, SAMPLE_FEED)
    day = feed.parse_date("2026-11-16")
    r3 = [d for d in feed.departures("S3", day) if d.route_name == "3"]
    assert [d.trip_id for d in r3] == ["R3_tpl"]
    assert len(feed.trips) == len(set(feed.trips))


def test_unknown_policy_rejected():
    with pytest.raises(ValueError):
        Policy(frequencies="expand")


def test_write_csv_format(tmp_path):
    out = write_csv(tmp_path / "sub" / "t.csv", ["route", "value"], [["Д1", 1.5], ["2", None]])
    assert out.read_bytes() == "route,value\nД1,1.5\n2,\n".encode("utf-8")
    with pytest.raises(ValueError):
        write_csv(tmp_path / "bad.csv", ["a"], [[1, 2]])
