from dataclasses import astuple

import pytest

from rq.gtfs_tools import parse_time
from rq.route import route_metrics


@pytest.mark.parametrize(
    "times, expected",
    [
        ([], (0, 600, 300)),                     # пустое окно
        ([300], (1, 300, 150)),                  # один рейс
        ([300, 300], (2, 300, 150)),             # два разных рейса одновременно
        ([-1, 0, 600, 601], (1, 600, 300)),      # начало включено, конец исключён
        ([60, 600], (1, 540, 246)),              # цензурирование правого края
    ],
)
def test_edges(times, expected):
    assert astuple(route_metrics(times, 0, 600)) == pytest.approx(expected)


def test_service_day_after_midnight():
    times = [parse_time(t) for t in ("00:15:00", "24:15:00", "24:45:00", "25:00:00")]
    assert astuple(route_metrics(times, 86400, 90000)) == pytest.approx((2, 1800, 675))


# Независимая контрольная синтетика. Не заменяет уже написанные сценарии T06.
@pytest.mark.parametrize(
    "minutes, expected",
    [
        ([5, 15, 25, 35, 45, 55], (6, 600, 275)),
        ([5, 6, 25, 26, 45, 46], (6, 1140, 473)),
        ([5, 10, 15, 45, 50, 55], (6, 1800, 525)),
    ],
)
def test_synthetic(minutes, expected):
    assert astuple(route_metrics([60 * m for m in minutes], 0, 3600)) == pytest.approx(expected)