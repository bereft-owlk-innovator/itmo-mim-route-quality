"""Показатели качества обслуживания остановок."""

from __future__ import annotations

from datetime import date
from typing import Iterable

import networkx as nx

from rq.gtfs_tools import Feed, is_monotone


def expected_wait_seconds(
    times: Iterable[int],
    start: int,
    end: int,
) -> float | None:
    """
    Математическое ожидание времени ожидания транспорта.

    Пассажир приходит равномерно на интервале [start, end).

    Все значения времени задаются в секундах
    от начала суток обслуживания.

    Возвращает None, если расписание не позволяет
    вычислить ожидание для всего окна.
    """
    if start >= end:
        raise ValueError("Invalid time window")

    departures = sorted(set(times))

    left = start
    integral = 0.0

    for departure in departures:
        if departure <= left:
            continue

        right = min(departure, end)

        integral += (right - left) * (
            departure - (left + right) / 2
        )

        left = right

        if left == end:
            return integral / (end - start)

    return None


def departures_to(
    feed: Feed,
    stop_id: str,
    target_id: str,
    day: date,
) -> list[int]:
    """
    Возвращает времена отправления всех активных рейсов,
    позволяющих доехать от stop_id до target_id.
    """
    if stop_id == target_id:
        raise ValueError(
            "Origin and destination must be different"
        )

    no_pickup, no_drop_off = feed.stop_restrictions()

    departures = []

    for trip_id in feed.active_trips(day):
        rows = feed.stop_times.get(trip_id, [])

        if not is_monotone(rows):
            continue

        target_found = False

        for row in reversed(rows):
            key = (trip_id, row.seq)

            if (
                row.stop_id == target_id
                and key not in no_drop_off
            ):
                target_found = True

            if (
                target_found
                and row.stop_id == stop_id
                and key not in no_pickup
            ):
                departure = (
                    row.dep
                    if row.dep is not None
                    else row.arr
                )

                if departure is not None:
                    departures.extend(
                        departure + shift
                        for shift in feed.trip_shifts(trip_id)
                    )

    return sorted(departures)


def build_stop_graph(
    feed: Feed,
    day: date,
) -> nx.DiGraph:
    """
    Строит ориентированный граф транспортной сети.

    Вершины — остановки.
    Рёбра — последовательные остановки рейса.
    Вес — минимальное время переезда в секундах.
    """
    graph = nx.DiGraph()

    for trip_id in feed.active_trips(day):
        rows = feed.stop_times.get(trip_id, [])

        if not is_monotone(rows):
            continue

        graph.add_nodes_from(
            row.stop_id for row in rows
        )

        for current, following in zip(rows, rows[1:]):
            departure = (
                current.dep
                if current.dep is not None
                else current.arr
            )

            arrival = (
                following.arr
                if following.arr is not None
                else following.dep
            )

            if departure is None or arrival is None:
                continue

            travel_time = arrival - departure

            if travel_time < 0:
                continue

            u = current.stop_id
            v = following.stop_id

            if graph.has_edge(u, v):
                graph[u][v]["weight"] = min(
                    graph[u][v]["weight"],
                    travel_time,
                )
            else:
                graph.add_edge(
                    u,
                    v,
                    weight=travel_time,
                )

    return graph


def reachability(
    graph: nx.DiGraph,
    origin: str,
    limit_s: int = 1800,
) -> float | None:
    """
    Доля остальных остановок, достижимых
    за заданное время движения.
    """
    if limit_s < 0:
        raise ValueError("Negative time limit")

    if origin not in graph:
        return None

    if graph.number_of_nodes() < 2:
        return None

    distances = nx.single_source_dijkstra_path_length(
        graph,
        source=origin,
        cutoff=limit_s,
        weight="weight",
    )

    reachable = len(distances) - 1
    total = graph.number_of_nodes() - 1

    return reachable / total
