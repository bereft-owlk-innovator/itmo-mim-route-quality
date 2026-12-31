"""Проверка показателей транспортной сети."""

from types import SimpleNamespace

import pytest

from rq.gtfs_tools import StopTime
from rq.network_wait import collect_times, summarize


def test_equal_stop_weights_and_unknown_district():
    """
    Проверка равенства весов остановок
    и обработки неопределённого района.
    """

    stops = {
        "A": {"district": "X"},
        "B": {"district": "Y"},
        "C": {},
    }

    times = {
        ("A", "1", "0"): [300],
        ("A", "1", "1"): [900],
        ("B", "2", "0"): [900],
        ("C", "3", ""): [300],
    }

    rows = {
        (level, district): values
        for level, district, *values
        in summarize(times, stops, 0, 600)
    }

    # Остановка A:
    # направление 0 -> 150 секунд,
    # направление 1 -> 300 секунд,
    # среднее -> 225 секунд.
    assert rows["district", "X"] == [
        1, 2, 1, 225,
    ]

    # Город:
    # (225 + 300) / 2 = 262.5 секунды.
    assert rows["city", ""] == [
        2, 3, 2, 262.5,
    ]

    # Остановка без определённого района.
    assert rows["unassigned", ""] == [
        1, 1, 0, 150,
    ]

    # Вся сеть:
    # (225 + 300 + 150) / 3 = 225 секунд.
    assert rows["network", ""] == [
        3, 4, 2, 225,
    ]


def test_departure_selection():
    """
    Проверка запрещённых посадок, конечных остановок
    и временных сдвигов интервальных рейсов.
    """

    feed = SimpleNamespace(
        stops={
            stop_id: {}
            for stop_id in "ABC"
        },

        trips={
            "t": {"route_id": "r"},
        },

        active_trips=lambda day: ["t"],

        trip_shifts=lambda trip_id: [0, 120],

        stop_restrictions=lambda: (
            {("t", 2)},
            set(),
        ),

        stop_times={
            "t": [
                StopTime(stop_id, i, i * 60, i * 60)
                for i, stop_id in enumerate("ABC", 1)
            ],
        },
    )

    result = collect_times(feed, None)

    # B исключена из-за запрета посадки.
    # C исключена как конечная остановка.
    # Для A учитываются оба временных сдвига.
    assert result == {
        ("A", "r", ""): [60, 180],
    }


def test_no_boardings():
    """Проверка отсутствия доступных посадок."""

    with pytest.raises(ValueError):
        list(
            summarize(
                {},
                {},
                0,
                600,
            )
        )
