"""Пешеходные связи и правила обычной пересадки GTFS."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import product

from rq.gtfs_tools import Feed

EARTH_RADIUS_M = 6_371_000


@dataclass(frozen=True)
class _Rule:
    from_trip: str
    to_trip: str
    from_route: str
    to_route: str
    transfer_type: str
    minimum_s: int
    platform_specificity: int

    @property
    def specificity(self) -> tuple[int, int, int]:
        trips = int(bool(self.from_trip)) + int(bool(self.to_trip))
        routes = int(bool(self.from_route) and not self.from_trip) + int(bool(self.to_route) and not self.to_trip)
        return trips, routes, self.platform_specificity

    def matches(self, from_trip: str, to_trip: str, from_route: str, to_route: str) -> bool:
        return all(not expected or expected == actual for expected, actual in (
            (self.from_trip, from_trip), (self.to_trip, to_trip),
            (self.from_route, from_route), (self.to_route, to_route),
        ))


@dataclass(frozen=True)
class TransferLink:
    walk_s: int
    within_radius: bool
    rules: tuple[_Rule, ...] = ()

    def minimum_s(self, from_trip: str, to_trip: str, from_route: str, to_route: str, slack_s: int) -> int | None:
        rule = next((r for r in self.rules if r.matches(from_trip, to_trip, from_route, to_route)), None)
        if rule is None:
            return self.walk_s + slack_s if self.within_radius else None
        if rule.transfer_type == "3":
            return None
        return max(self.walk_s + slack_s, rule.minimum_s)


def _point(stop: dict) -> tuple[float, float, float] | None:
    try:
        lat = float(stop.get("stop_lat", ""))
        lon = float(stop.get("stop_lon", ""))
    except (ValueError, TypeError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    lat, lon = math.radians(lat), math.radians(lon)
    return (
        EARTH_RADIUS_M * math.cos(lat) * math.cos(lon),
        EARTH_RADIUS_M * math.cos(lat) * math.sin(lon),
        EARTH_RADIUS_M * math.sin(lat),
    )


def _arc_length(chord: float) -> float:
    return 2 * EARTH_RADIUS_M * math.asin(min(chord / (2 * EARTH_RADIUS_M), 1.0))


class TransferNetwork:
    """Соседние остановки и направленные исключения из transfers.txt."""

    def __init__(self, feed: Feed, radius_m: float, speed_m_s: float):
        if not math.isfinite(radius_m) or radius_m < 0:
            raise ValueError("Радиус перехода должен быть конечным и неотрицательным")
        if not math.isfinite(speed_m_s) or speed_m_s <= 0:
            raise ValueError("Скорость ходьбы должна быть конечной и положительной")
        self.radius_m = radius_m
        self.speed_m_s = speed_m_s
        self.points = {stop_id: point for stop_id, row in feed.stops.items() if (point := _point(row)) is not None}
        self.cells = defaultdict(list)
        if radius_m:
            for stop_id, point in self.points.items():
                self.cells[self._cell(point)].append(stop_id)
        self.rules = self._read_rules(feed)
        self._neighbors: dict[str, dict[str, TransferLink]] = {}

    def _cell(self, point):
        return tuple(math.floor(coordinate / self.radius_m) for coordinate in point)

    @staticmethod
    def _read_rules(feed: Feed) -> dict[str, dict[str, tuple[_Rule, ...]]]:
        children = defaultdict(list)
        for stop_id, row in feed.stops.items():
            parent = row.get("parent_station")
            if parent:
                children[parent].append(stop_id)

        rules = defaultdict(lambda: defaultdict(list))
        for row in feed.transfer_rows:
            transfer_type = row.get("transfer_type") or "0"
            origin, dest = row.get("from_stop_id"), row.get("to_stop_id")
            if not origin or not dest or transfer_type not in ("0", "1", "2", "3", "5"):
                continue
            origins = (origin, *children[origin])
            destinations = (dest, *children[dest])
            for from_stop, to_stop in product(origins, destinations):
                rules[from_stop][to_stop].append(_Rule(
                    row.get("from_trip_id") or "", row.get("to_trip_id") or "",
                    row.get("from_route_id") or "", row.get("to_route_id") or "",
                    transfer_type, int(row.get("min_transfer_time") or 0),
                    int(from_stop == origin) + int(to_stop == dest),
                ))
        return {
            origin: {
                target: tuple(sorted(matches, key=lambda rule: rule.specificity, reverse=True))
                for target, matches in destinations.items()
            }
            for origin, destinations in rules.items()
        }

    def from_stop(self, stop_id: str) -> dict[str, TransferLink]:
        if stop_id in self._neighbors:
            return self._neighbors[stop_id]

        links = {stop_id: TransferLink(0, True)}
        point = self.points.get(stop_id)
        if self.radius_m and point is not None:
            adjacent = (range(axis - 1, axis + 2) for axis in self._cell(point))
            for cell in product(*adjacent):
                for other in self.cells.get(cell, ()):
                    distance = _arc_length(math.dist(point, self.points[other]))
                    if distance <= self.radius_m:
                        links[other] = TransferLink(math.ceil(distance / self.speed_m_s), True)

        for other, rules in self.rules.get(stop_id, {}).items():
            if other in links:
                links[other] = TransferLink(links[other].walk_s, True, rules)
            else:
                target = self.points.get(other)
                walk_s = math.ceil(_arc_length(math.dist(point, target)) / self.speed_m_s) if point and target else 0
                links[other] = TransferLink(walk_s, False, rules)

        self._neighbors[stop_id] = links
        return links
