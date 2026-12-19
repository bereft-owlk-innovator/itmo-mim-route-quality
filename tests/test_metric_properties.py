"""Проверка математических свойств показателей T13 и T14."""

from datetime import date
from types import SimpleNamespace

import pytest

from rq.gtfs_tools import StopTime
from rq.route import route_metrics
from rq.stop import (
    build_stop_graph,
    departures_to,
    expected_wait_seconds,
    reachability,
)


DAY = date(2026, 12, 8)


def feed_for(trips):
    """Создание искусственного GTFS для проверки показателей."""

    rows = {
        trip_id: [
            StopTime(stop, i, time, time)
            for i, (stop, time) in enumerate(events, 1)
        ]
        for trip_id, events in trips.items()
    }

    return SimpleNamespace(
        stop_times=rows,
        active_trips=lambda day: list(rows),
        trip_shifts=lambda trip_id: [0],
        stop_restrictions=lambda: (set(), set()),
    )


def test_relabel_and_shift_across_midnight():
    """
    Проверка инвариантности относительно переименования
    остановок и одновременного сдвига расписания и окна.
    """

    def metrics(a, b, offset):
        feed = feed_for({
            str(i): [
                (a, t + offset),
                (b, t + offset + 60),
            ]
            for i, t in enumerate([0, 600, 1500])
        })

        times = departures_to(feed, a, b, DAY)

        graph = build_stop_graph(feed, DAY)

        return (
            route_metrics(
                times,
                offset,
                offset + 1200,
            ),
            expected_wait_seconds(
                times,
                offset,
                offset + 1200,
            ),
            reachability(graph, a, 60),
        )

    original = metrics("A", "B", 0)

    assert original[1:] == (450, 1)

    # Переименование остановок.
    assert metrics("X", "Y", 0) == original

    # Сдвиг расписания с переходом через полночь.
    assert metrics("A", "B", 86100) == original


@pytest.mark.parametrize(
    "extra",
    [0, 60, 300, 600, 900, 1199],
)
def test_extra_departure(extra):
    """
    Добавление отправления не должно увеличивать
    максимальный интервал и среднее время ожидания.
    """

    times = [0, 600, 1500]
    more = times + [extra]

    before = route_metrics(times, 0, 1200)
    after = route_metrics(more, 0, 1200)

    # Количество отправлений увеличивается на единицу.
    assert after.departures == before.departures + 1

    # Максимальный интервал не увеличивается.
    assert after.max_gap_s <= before.max_gap_s

    # Усечённое ожидание маршрута не увеличивается.
    assert after.truncated_wait_s <= before.truncated_wait_s

    # Ожидание транспорта на остановке не увеличивается.
    wait_before = expected_wait_seconds(
        times,
        0,
        1200,
    )

    wait_after = expected_wait_seconds(
        more,
        0,
        1200,
    )

    assert wait_after <= wait_before


def test_fixed_window_is_not_shift_invariant():
    """
    Контрпример для сдвига расписания
    при фиксированных границах окна.
    """

    before = route_metrics([300], 0, 600)
    after = route_metrics([600], 0, 600)

    assert before.max_gap_s == 300
    assert after.max_gap_s == 600


def test_new_stop_can_reduce_fraction():
    """
    Контрпример монотонности относительной достижимости
    при добавлении рейса с новой остановкой.
    """

    trips = {
        "r1": [
            ("A", 0),
            ("B", 60),
        ],
    }

    def score():
        feed = feed_for(trips)
        graph = build_stop_graph(feed, DAY)

        return reachability(graph, "A", 60)

    # Из A достижима единственная другая остановка B.
    assert score() == 1

    # Добавляем рейс до новой остановки C.
    trips["r2"] = [
        ("B", 60),
        ("C", 120),
    ]

    # C недоступна за 60 секунд из A.
    assert score() == 0.5

    # Добавляем прямое сообщение A -> C.
    trips["r3"] = [
        ("A", 0),
        ("C", 60),
    ]

    assert score() == 1
