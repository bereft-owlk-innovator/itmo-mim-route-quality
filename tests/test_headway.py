from datetime import date

import pytest

from rq import DEFAULT_POLICY, load_feed
from rq.headway import COLUMNS, best_single_move, comparison_rows, even_departures
from rq.policy_compare import Objects
from rq.route import route_metrics

from conftest import SAMPLE_FEED


@pytest.mark.parametrize("times", [[], [30], [30, 50], [10, 20, 30, 40], [30, 30, 30]])
def test_no_room_for_improvement(times):
    assert even_departures(times) == best_single_move(times) == times


def test_equalize_after_midnight_with_coincident_departures():
    times = [86400, 86400, 86403, 86410]
    assert even_departures(times) == [86400, 86403, 86407, 86410]
    assert best_single_move(times) == [86400, 86400, 86405, 86410]
    assert times == [86400, 86400, 86403, 86410]


def test_best_move_matches_exhaustive_search():
    times = [3, 5, 6, 19, 20, 24]
    candidates = (
        times[:i] + [t] + times[i + 1:]
        for i in range(1, len(times) - 1)
        for t in range(times[i - 1], times[i + 1] + 1)
    )
    best = min(route_metrics(row, 0, 30).truncated_wait_s for row in candidates)
    assert route_metrics(best_single_move(times), 0, 30).truncated_wait_s == best


def test_sample_window_preserves_endpoints_and_excludes_right_edge():
    feed = load_feed(DEFAULT_POLICY, SAMPLE_FEED)
    start = 6 * 3600
    objects = Objects({"weekday": date(2026, 12, 8)}, {"peak": (start, start + 2400)}, ("R1",))
    values, = comparison_rows(feed, objects)
    row = dict(zip(COLUMNS, values, strict=True))
    # S1 в 06:00, 06:06, 06:16, 06:24, 06:34. Отправление в 06:40 вне окна.
    assert (row["stop_id"], row["departures"], row["first_s"], row["last_s"]) == ("S1", 5, start, start + 2040)
    assert (row["move_from_s"], row["move_to_s"]) == (start + 360, start + 480)
    assert (row["wait_s"], row["one_wait_s"], row["even_wait_s"]) == (252, 246, 243.75)
    assert (row["one_saving_s"], row["even_saving_s"]) == (6, 8.25)
    assert (row["even_moved"], row["even_max_shift_s"]) == (3, 150)
