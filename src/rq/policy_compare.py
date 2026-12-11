"""Сравнение политик обработки frequencies.txt: число рейсов и ожидание W (rq.route) по маршрутам из конфига."""
from __future__ import annotations

import datetime as dt
from collections import Counter
from dataclasses import dataclass

import yaml

from rq.feed import ROOT
from rq.gtfs_tools import parse_time
from rq.policy import FREQUENCIES_MODES
from rq.route import direction_series, route_metrics

OBJECTS_PATH = ROOT / "config" / "objects.yaml"
BASELINE = "keep_trips"


@dataclass(frozen=True)
class Objects:
    days: dict[str, dt.date]
    windows: dict[str, tuple[int, int]]
    routes: tuple[str, ...]


@dataclass(frozen=True)
class PolicyRow:
    date: dt.date
    day_type: str
    route_id: str
    route_name: str
    direction_id: str
    stop_id: str
    window: str
    trips: dict[str, int]
    wait_s: dict[str, float]


def load_objects(path=OBJECTS_PATH) -> Objects:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return Objects(
        days={kind: dt.date.fromisoformat(day) for kind, day in raw["days"].items()},
        windows={name: (parse_time(a), parse_time(b)) for name, (a, b) in raw["windows"].items()},
        routes=tuple(str(route) for route in raw["routes"]),
    )


def trips_by_direction(feed, day, route_ids):
    """Действующие рейсы маршрутов по (route_id, direction_id) с учётом размножения политикой фида."""
    counts = Counter()
    for tid in feed.active_trips(day):
        trip = feed.trips[tid]
        if trip["route_id"] in route_ids:
            counts[trip["route_id"], trip.get("direction_id", "")] += len(feed.trip_shifts(tid))
    return counts


def compare_policies(feeds, objects: Objects) -> list[PolicyRow]:
    """feeds: имя политики -> Feed. Остановка направления выбирается по фиду BASELINE и общая для всех."""
    route_ids = set(objects.routes)
    anchors = direction_series(feeds[BASELINE], objects.days, objects.windows, route_ids)
    series = {
        name: direction_series(feed, objects.days, objects.windows, route_ids, anchors=anchors)
        for name, feed in feeds.items()
    }
    trips = {
        name: {kind: trips_by_direction(feed, day, route_ids) for kind, day in objects.days.items()}
        for name, feed in feeds.items()
    }

    rows = []
    for key in sorted(anchors):
        route_id, direction_id, stop_id = key
        for kind, day in objects.days.items():
            for window, (start, end) in objects.windows.items():
                rows.append(PolicyRow(
                    day, kind, route_id, feeds[BASELINE].route_name(route_id), direction_id, stop_id, window,
                    {name: trips[name][kind][route_id, direction_id] for name in feeds},
                    {name: route_metrics(series[name][key].get(kind, ()), start, end).truncated_wait_s
                     for name in feeds},
                ))
    return sorted(rows, key=lambda r: (r.route_id, r.direction_id, r.date, objects.windows[r.window]))


def table_columns(policies=FREQUENCIES_MODES):
    return (
        ["date", "day_type", "route_id", "route_name", "direction_id", "stop_id", "window"]
        + [f"trips_{name}" for name in policies]
        + [f"wait_s_{name}" for name in policies]
    )


def table_rows(rows, policies=FREQUENCIES_MODES):
    return [
        [r.date.isoformat(), r.day_type, r.route_id, r.route_name, r.direction_id, r.stop_id, r.window]
        + [r.trips[name] for name in policies]
        + [r.wait_s[name] for name in policies]
        for r in rows
    ]
