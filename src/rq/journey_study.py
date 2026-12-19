"""Входные объекты и таблицы расчёта поездок для раздела 7."""
from __future__ import annotations

import csv
import datetime as dt
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import yaml

from rq import DEFAULT_POLICY, load_feed
from rq.feed import ROOT
from rq.gtfs_tools import Feed, format_time, parse_time
from rq.journey import JourneyPlanner
from rq.journey_metrics import departure_times, travel_time_stats
from rq.tables import TABLES

PROFILE_CSV = TABLES / "journey_profiles.csv"
COMPARISON_CSV = TABLES / "journey_comparison.csv"
OBJECTS_YAML = ROOT / "config" / "objects.yaml"
NO_BOARDING_OR_ALIGHTING = re.compile(r"\b(?:посадки|высадки)(?:\s+и\s+|\s*[/–-]\s*)(?:посадки|высадки) нет\b")

PROFILE_COLUMNS = (
    "pair_id", "pair_name", "origin", "dest", "origin_district", "dest_district",
    "day_type", "date", "feed_policy", "active_trips", "usable_trips", "slack_s", "walk_radius_m", "walk_speed_m_s",
    "t_depart_s", "t_depart_hms", "direct_time_s", "transfer_time_s",
    "direct_route", "transfer_routes", "transfer_from_stop", "transfer_to_stop", "transfer_walk_s",
)

COMPARISON_COLUMNS = (
    "pair_id", "pair_name", "origin_district", "dest_district", "day_type", "date", "window",
    "feed_policy", "active_trips", "usable_trips", "slack_s", "walk_radius_m", "walk_speed_m_s", "samples",
    "direct_reachable",
    "transfer_reachable", "best_reachable", "direct_mean_s", "direct_p90_s", "transfer_mean_s",
    "transfer_p90_s", "best_mean_s", "best_p90_s", "both_reachable", "transfer_faster",
    "direct_faster", "ties", "max_transfer_saving_s",
)


@dataclass(frozen=True)
class JourneyPair:
    id: str
    name: str
    origin: str
    dest: str
    origin_district: str
    dest_district: str


@dataclass(frozen=True)
class Study:
    days: tuple[tuple[str, dt.date], ...]
    pairs: tuple[JourneyPair, ...]
    windows: dict[str, tuple[int, int]]
    period: range
    slack_s: int
    walk_radius_m: float
    walk_speed_m_s: float


def _window(config: dict) -> tuple[int, int]:
    start = parse_time(config["start"])
    end = parse_time(config["end"])
    if start is None or end is None:
        raise ValueError("В конфиге нужно указать обе границы окна")
    return start, end


def read_study(path: Path = OBJECTS_YAML) -> Study:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    options = config["journeys"]
    period = departure_times(*_window(options["profile"]), options["step_s"])
    windows = {key: _window(value) for key, value in options["windows"].items()}
    if any(not period.start <= start < end <= period.stop for start, end in windows.values()):
        raise ValueError("Окна сравнения должны лежать в пределах дневного профиля")
    pairs = tuple(sorted((JourneyPair(**pair) for pair in options["pairs"]), key=lambda pair: pair.id))
    if len({pair.id for pair in pairs}) != len(pairs) or any(pair.origin == pair.dest for pair in pairs):
        raise ValueError("Нужны уникальные идентификаторы пар и разные начальная и конечная остановки")
    return Study(
        tuple(sorted((name, dt.date.fromisoformat(str(value))) for name, value in config["days"].items())),
        pairs,
        windows, period, options["slack_s"], options["walk_radius_m"], options["walk_speed_m_s"],
    )


def load_study_feed(clean_path: str | Path = "clean") -> tuple[Feed, str, str]:
    return load_feed(DEFAULT_POLICY, clean_path), "clean", "spec"


def named_stop_restrictions(feed: Feed) -> tuple[frozenset[str], frozenset[str]]:
    """Явные ограничения посадки и высадки в названиях платформ этого фида."""
    no_pickup = set()
    no_drop_off = set()
    for stop_id, row in feed.stops.items():
        name = " ".join((row.get("stop_name") or "").casefold().split()).rstrip(" .)")
        both = NO_BOARDING_OR_ALIGHTING.search(name)
        if both or name.endswith(("посадки нет", ", высадка")):
            no_pickup.add(stop_id)
        if both or name.endswith(("высадки нет", ", посадка")):
            no_drop_off.add(stop_id)
    return frozenset(no_pickup), frozenset(no_drop_off)


def graph_rows(feed: Feed, study: Study) -> Iterator[tuple]:
    for day_type, day in study.days:
        graph = feed.build_routes_graph(walk_limit_m=study.walk_radius_m, day=day)
        directions = feed.collect_directions(day)
        for pair in study.pairs:
            origins = {repr(key) for key, stops in directions.items() if pair.origin in stops}
            destinations = {repr(key) for key, stops in directions.items() if pair.dest in stops}
            candidates = sum(len(destinations.intersection(graph[u])) for u in origins)
            yield (
                pair.id, day_type, day.isoformat(), feed.stop_district(pair.origin),
                feed.stop_district(pair.dest), len(origins & destinations), candidates,
            )


def profile_rows(
    feed: Feed, study: Study, feed_policy: str, calendar_mode: str,
) -> Iterator[tuple]:
    no_pickup, no_drop_off = named_stop_restrictions(feed)
    for day_type, day in study.days:
        planner = JourneyPlanner(
            feed, day, calendar_mode=calendar_mode,
            walk_radius_m=study.walk_radius_m, walk_speed_m_s=study.walk_speed_m_s,
            pickup_excluded=no_pickup, drop_off_excluded=no_drop_off,
        )
        for pair in study.pairs:
            direct, transfer = planner.profiles(pair.origin, pair.dest, study.slack_s)
            for t_depart in study.period:
                d, t = direct.at(t_depart), transfer.at(t_depart)
                yield (
                    pair.id, pair.name, pair.origin, pair.dest, pair.origin_district, pair.dest_district,
                    day_type, day.isoformat(), feed_policy, planner.active_trip_count, len(planner.trips),
                    study.slack_s, study.walk_radius_m, study.walk_speed_m_s,
                    t_depart, format_time(t_depart),
                    d.duration_s if d is not None else None,
                    t.duration_s if t is not None else None,
                    feed.route_name(d.legs[0].route_id) if d is not None else None,
                    " → ".join(feed.route_name(leg.route_id) for leg in t.legs) if t is not None else None,
                    t.legs[0].dest if t is not None else None,
                    t.legs[1].origin if t is not None else None,
                    t.transfer_walk_s[0] if t is not None else None,
                )


def read_profiles(path: Path = PROFILE_CSV) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def csv_seconds(value: str) -> int | None:
    return int(value) if value else None


def comparison_rows(study: Study, rows: list[dict[str, str]]) -> Iterator[tuple]:
    groups = defaultdict(list)
    for row in rows:
        groups[row["pair_id"], row["date"]].append(row)
    for pair in study.pairs:
        for day_type, day in study.days:
            series = groups[pair.id, day.isoformat()]
            if sorted(int(row["t_depart_s"]) for row in series) != list(study.period):
                raise ValueError(f"Пересчитайте профиль для {pair.id} на {day.isoformat()}")
            meta = series[0]
            if (
                (meta["origin"], meta["dest"]) != (pair.origin, pair.dest)
                or int(meta["slack_s"]) != study.slack_s
                or float(meta["walk_radius_m"]) != study.walk_radius_m
                or float(meta["walk_speed_m_s"]) != study.walk_speed_m_s
            ):
                raise ValueError(f"Параметры профиля {pair.id} на {day.isoformat()} изменились. Пересчитайте профиль.")
            for name, (start_s, end_s) in study.windows.items():
                sample = [
                    (csv_seconds(row["direct_time_s"]), csv_seconds(row["transfer_time_s"]))
                    for row in series if start_s <= int(row["t_depart_s"]) < end_s
                ]
                direct = travel_time_stats(d for d, _ in sample)
                transfer = travel_time_stats(t for _, t in sample)
                best = travel_time_stats(min((x for x in (d, t) if x is not None), default=None) for d, t in sample)
                savings = [d - t for d, t in sample if d is not None and t is not None]
                yield (
                    pair.id, pair.name, pair.origin_district, pair.dest_district, day_type, day.isoformat(), name,
                    meta["feed_policy"], meta["active_trips"], meta["usable_trips"], meta["slack_s"],
                    meta["walk_radius_m"], meta["walk_speed_m_s"], len(sample),
                    direct.reachable, transfer.reachable, best.reachable,
                    direct.mean_s, direct.p90_s, transfer.mean_s, transfer.p90_s, best.mean_s, best.p90_s,
                    len(savings), sum(s > 0 for s in savings), sum(s < 0 for s in savings), savings.count(0),
                    max(savings, default=None),
                )
