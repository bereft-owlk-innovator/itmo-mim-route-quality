"""Предварительный выбор объектов и сверка с календарём T07 и графом T16."""
from __future__ import annotations

import datetime as dt
import re
from functools import cache
from pathlib import Path

import networkx as nx
import yaml

from rq.feed import ROOT
from rq.gtfs_tools import Feed, parse_time
from rq.qa.calendar import FEED_DATE, active_trips_by_day, pick_typical_days

OBJECTS_PATH = ROOT / "config" / "objects.yaml"


def load_objects(path=OBJECTS_PATH) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def selected_days(cfg, *, require_weekend: bool = True) -> dict[str, dt.date]:
    values = cfg.get("days")
    days = {}
    for key in ("weekday", "weekend"):
        if key == "weekend" and not require_weekend and not values.get(key):
            continue
        if not isinstance(values, dict) or not values.get(key):
            raise ValueError(f"Нужно указать days.{key}")
        try:
            day = dt.date.fromisoformat(str(values[key]))
        except ValueError as exc:
            raise ValueError(f"В days.{key} нужна дата ГГГГ-ММ-ДД") from exc
        days[key] = day
    if days["weekday"].weekday() >= 5:
        raise ValueError("В days.weekday нужна будняя дата")
    if "weekend" in days and days["weekend"].weekday() < 5:
        raise ValueError("В days.weekend нужна суббота или воскресенье")
    return days


def selected_windows(cfg) -> dict[str, tuple[int, int]]:
    bounds = cfg.get("windows")
    if not isinstance(bounds, dict) or len(bounds) != 2:
        raise ValueError("Нужны два временных окна")
    windows = {}
    for name, pair in bounds.items():
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError(f"В windows.{name} нужны две границы")
        if not all(isinstance(t, str) and re.fullmatch(r"\d+:[0-5]\d:[0-5]\d", t) for t in pair):
            raise ValueError(f"В windows.{name} нужно время ЧЧ:ММ:СС")
        start, end = map(parse_time, pair)
        if start is None or end is None or not 0 <= start < end:
            raise ValueError(f"В windows.{name} начало должно быть строго раньше конца")
        windows[name] = (start, end)
    return windows


def route_ids(cfg, key="routes") -> tuple[str, ...]:
    """В конфиге хранятся строковые route_id в порядке сравнения."""
    ids = cfg.get(key)
    if not isinstance(ids, list) or not all(isinstance(rid, str) and rid.strip() for rid in ids):
        raise ValueError(f"В {key} нужен список строковых route_id")
    if len(set(ids)) < 5:
        raise ValueError(f"В {key} нужно не менее пяти различных route_id")
    return tuple(ids)


def selected_routes(feed: Feed, cfg, key="routes") -> set[str]:
    ids = set(route_ids(cfg, key))
    unknown = ids - feed.routes.keys()
    if unknown:
        raise ValueError(f"В {key} неизвестные route_id: {sorted(unknown)}")
    return ids


def check_t07(raw: Feed, clean: Feed, cfg):
    configured = selected_days(cfg)
    activity = active_trips_by_day(raw, FEED_DATE, mode="ignore_end_date")
    expected = dict(zip(("weekday", "weekend"), pick_typical_days(raw, activity, FEED_DATE)))
    for kind, day in configured.items():
        if day != expected[kind]:
            raise ValueError(f"T07: {kind}: в конфиге {day}, повторный выбор даёт {expected[kind]}")
        active = clean.active_trips(day)
        if not active:
            raise ValueError(f"T07: на {day} в clean нет действующих рейсов")
        routes = {clean.trips[tid]["route_id"] for tid in active}
        print(f"T07 {kind} {day}: {len(active)} рейсов / {len(routes)} маршрутов в clean")


def stop_candidates(feed: Feed, spec) -> frozenset[str]:
    if "stop_ids" in spec:
        if not isinstance(spec["stop_ids"], (list, tuple)):
            raise ValueError("stop_ids должен быть списком")
        ids = frozenset(map(str, spec["stop_ids"]))
    elif spec.get("pattern"):
        def normalize(text):
            return " ".join(re.sub(r"[^\w]+", " ", text.lower().replace("ё", "е")).split())

        ids = frozenset(
            sid for sid, row in feed.stops.items()
            if row.get("location_type", "") in ("", "0")
            and re.search(spec["pattern"], normalize(row.get("stop_name", "")))
        )
    else:
        raise ValueError("Нужен список stop_ids или шаблон pattern")
    if not ids or any(sid not in feed.stops for sid in ids):
        raise ValueError(f"Нет подходящих остановок или есть неизвестные stop_id: {spec}")

    # У группы должен быть один район, подтверждённый для каждой платформы.
    for sid in sorted(ids):
        district = feed.stops[sid].get("district")
        if not district or district != spec.get("district"):
            raise ValueError(
                f"stop_id {sid}: в конфиге район {spec.get('district')!r}, "
                f"по координатам {district or 'не определён'}"
            )
    return ids


def transfer_counter(feed: Feed, cfg):
    """Возвращает функцию min_transfers(day, origins, destinations) для групп stop_id."""
    districts = set(cfg["districts"])
    radius = cfg["journeys"]["walk_radius_m"]

    @cache
    def network(day):
        graph = feed.build_routes_graph(day=day, target_districts=districts, walk_limit_m=radius)
        directions = feed.collect_directions(day, target_districts=districts)
        # В build_routes_graph вершина обозначена repr((route_id, direction_id)).
        return graph, {repr(key): stops for key, stops in directions.items()}

    def min_transfers(day, origins, destinations) -> int | None:
        graph, directions = network(day)
        starts = {node for node, stops in directions.items() if stops & origins}
        ends = {node for node, stops in directions.items() if stops & destinations}
        if not starts or not ends:
            return None
        for distance, layer in enumerate(nx.bfs_layers(graph, starts)):
            if ends.intersection(layer):
                return distance
        return None

    return min_transfers


def check_t16(feed: Feed, cfg, min_transfers=None):
    """Проверяет границы и минимум пересадок на обе даты. Возвращает строки таблицы."""
    days = selected_days(cfg)
    for key in ("districts", "stops", "pairs"):
        if not cfg.get(key):
            raise ValueError(f"T16: заполните {key} в objects.yaml")
    districts = set(cfg["districts"])
    groups = cfg["stops"]
    pairs = cfg["pairs"]
    resolved = {name: stop_candidates(feed, spec) for name, spec in groups.items()}
    # stop_candidates уже сверил каждую платформу с одним районом группы.
    actual = {name: feed.stops[min(ids)]["district"] for name, ids in resolved.items()}
    inside = {name for name, district in actual.items() if district in districts}
    if len({resolved[name] for name in inside}) < 8:
        raise ValueError("Нужно ≥8 различных групп остановок внутри районов варианта")

    pair_ids = set()
    endpoints = set()
    for pair in pairs:
        pid, src, dst = pair.get("id"), pair.get("from"), pair.get("to")
        if not pid or pid in pair_ids:
            raise ValueError(f"T16: нужен уникальный id пары, получено {pid!r}")
        pair_ids.add(pid)
        if src not in resolved or dst not in resolved:
            raise ValueError(f"{pid}: неизвестная группа остановок {src} → {dst}")
        outside = dst not in inside
        if src not in inside or pair.get("outside") is not outside:
            raise ValueError(f"{pid}: проверьте районы концов пары и признак outside")
        if resolved[src] & resolved[dst]:
            raise ValueError(f"{pid}: группы отправления и назначения пересекаются")
        endpoints.add((resolved[src], resolved[dst]))
    if len(endpoints) < 5:
        raise ValueError("Нужно ≥5 различных пар")
    if not any(pair["to"] not in inside for pair in pairs):
        raise ValueError("Нет пары с пунктом назначения вне районов команды")

    if min_transfers is None:
        min_transfers = transfer_counter(feed, cfg)
    rows = []
    for pair in pairs:
        src, dst = pair["from"], pair["to"]
        for kind, day in days.items():
            n = min_transfers(day, resolved[src], resolved[dst])
            if n is None or n < 1:
                reason = "нет пути" if n is None else f"пересадок: {n}"
                raise ValueError(f"{pair['id']} {day}: нужна поездка с пересадкой ({reason})")
            rows.append((
                pair["id"], kind, day.isoformat(),
                src, " ".join(sorted(resolved[src])), actual[src],
                dst, " ".join(sorted(resolved[dst])), actual[dst],
                int(dst not in inside), n,
            ))
    return rows
