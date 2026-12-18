import datetime as dt

from rq.sensitivity import SLACK_VALUES_S, JourneyPair, sensitivity_rows
from rq.synthetic import make_regular_feed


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
