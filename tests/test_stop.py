from datetime import date
from types import SimpleNamespace

import networkx as nx
import pytest

from rq.gtfs_tools import StopTime
from rq.stop import (
    build_stop_graph,
    departures_to,
    expected_wait_seconds,
    reachability,
)


DAY = date(2026, 12, 8)


@pytest.mark.parametrize(
    ("times", "start", "end", "expected"),
    [
        # Равномерное расписание
        ([0, 600, 1200], 0, 1200, 300),

        # Паровозик
        ([0, 60, 1200], 0, 1200, 543),

        # Пустое расписание
        ([], 0, 1200, None),

        # Единственный рейс в конце окна
        ([1200], 0, 1200, 600),

        # Единственный рейс внутри окна
        ([600], 0, 1200, None),

        # Совпадающие времена
        ([0, 600, 600, 1200], 0, 1200, 300),

        # После 24:00
        ([90000], 89400, 90000, 300),

        # Рейс после конца окна
        ([1200], 300, 900, 600),

        # Обрезанные края окна
        ([0, 600, 1200], 300, 900, 300),
    ],
)
def test_expected_wait(
    times,
    start,
    end,
    expected,
):
    result = expected_wait_seconds(
        times,
        start,
        end,
    )

    assert result == expected


def test_invalid_window():
    with pytest.raises(ValueError):
        expected_wait_seconds([], 600, 600)


def test_bunching_increases_wait():
    regular = expected_wait_seconds(
        [0, 600, 1200],
        0,
        1200,
    )

    bunched = expected_wait_seconds(
        [0, 60, 1200],
        0,
        1200,
    )

    assert regular < bunched


def test_reachability():
    graph = nx.DiGraph()

    graph.add_edge("A", "B", weight=600)
    graph.add_edge("B", "C", weight=1200)
    graph.add_node("D")

    assert reachability(
        graph, "A", 600
    ) == pytest.approx(1 / 3)

    assert reachability(
        graph, "A", 1799
    ) == pytest.approx(1 / 3)

    assert reachability(
        graph, "A", 1800
    ) == pytest.approx(2 / 3)

    assert reachability(graph, "C") == 0

    assert reachability(graph, "X") is None


def test_single_node_graph():
    graph = nx.DiGraph()

    graph.add_node("A")

    assert reachability(graph, "A") is None


def make_feed():
    rows = {
        "T1": [
            StopTime("A", 1, 0, 0),
            StopTime("B", 2, 600, 600),
        ],
        "T2": [
            StopTime("B", 1, 1000, 1000),
            StopTime("C", 2, 1600, 1600),
        ],
        "T3": [
            StopTime("C", 1, 1100, 1100),
            StopTime("B", 2, 1700, 1700),
        ],
        "T4": [
            StopTime("B", 1, 900, 900),
            StopTime("C", 2, 1300, 1300),
        ],
        "T5": [
            StopTime("B", 1, 1000, 1000),
            StopTime("C", 2, 1400, 1400),
        ],
    }

    return SimpleNamespace(
        stops={s: {} for s in "ABC"},
        stop_times=rows,
        active_trips=lambda day: list(rows),
        trip_shifts=lambda trip_id: [0],
        stop_restrictions=lambda: (
            frozenset({("T5", 1)}),
            frozenset(),
        ),
    )


def test_departures_to():
    feed = make_feed()

    assert departures_to(
        feed, "B", "C", DAY
    ) == [900, 1000]

    assert departures_to(
        feed, "B", "A", DAY
    ) == []


def test_build_stop_graph():
    feed = make_feed()

    graph = build_stop_graph(feed, DAY)

    assert graph.number_of_nodes() == 3
    assert graph.number_of_edges() == 3

    assert graph["A"]["B"]["weight"] == 600
    assert graph["B"]["C"]["weight"] == 400
    assert graph["C"]["B"]["weight"] == 600


def test_shifted_departures():
    feed = make_feed()

    feed.trip_shifts = lambda trip_id: (
        [60, 660] if trip_id == "T2" else [0]
    )

    assert departures_to(
        feed, "B", "C", DAY
    ) == [900, 1060, 1660]
