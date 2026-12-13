import datetime as dt
import re

import yaml

from rq.feed import ROOT
from rq.gtfs_tools import parse_time
from rq.qa.calendar import FEED_DATE, active_trips_by_day, pick_typical_days


def load_objects():
    return yaml.safe_load((ROOT / "config" / "objects.yaml").read_text(encoding="utf-8"))


def selected_days(cfg):
    days = {key: dt.date.fromisoformat(str(value)) for key, value in cfg["days"].items() if value}
    if "weekday" not in days or days["weekday"].weekday() >= 5:
        raise ValueError("В days.weekday нужна будняя дата")
    if "weekend" in days and days["weekend"].weekday() < 5:
        raise ValueError("В days.weekend нужна суббота или воскресенье")
    return days


def selected_windows(cfg):
    windows = {name: tuple(map(parse_time, bounds)) for name, bounds in cfg["windows"].items()}
    if len(windows) != 2 or any(a is None or b is None or not 0 <= a < b
                               for a, b in windows.values()):
        raise ValueError("Нужны два окна с началом строго раньше конца")
    return windows


def selected_routes(feed, cfg):
    result = set()
    for spec in cfg["routes"]:
        ids = [
            rid for rid, row in feed.routes.items()
            if row.get("route_short_name", "").strip() == str(spec["number"])
            and row.get("route_type", "").strip() == str(spec["type"])
            and ("route_id" not in spec or rid == str(spec["route_id"]))
        ]
        if len(ids) != 1:
            raise ValueError(f"Маршрут {spec}: найдено {ids}. Сверьте номер, тип и route_id.")
        result.add(ids[0])
    if len(result) < 5:
        raise ValueError("Нужно не менее пяти различных route_id")
    return result


def check_t07(raw, clean, cfg):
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


def stop_candidates(feed, spec):
    if "stop_ids" in spec:
        ids = frozenset(map(str, spec["stop_ids"]))
    else:
        def normalize(text):
            return " ".join(re.sub(r"[^\w]+", " ", text.lower().replace("ё", "е")).split())

        ids = frozenset(
            sid for sid, row in feed.stops.items()
            if row.get("location_type", "") in ("", "0")
            and re.search(spec["pattern"], normalize(row.get("stop_name", "")))
        )
    if not ids or ids - feed.stops.keys():
        raise ValueError(f"Нет подходящих остановок или есть неизвестные stop_id: {spec}")
    return ids


def check_t16(feed, cfg, min_transfers):
    groups = cfg["stops"]
    districts = set(cfg["districts"])
    pairs = cfg["pairs"]
    if sum(s["district"] in districts for s in groups.values()) < 8:
        raise ValueError("Нужно ≥8 групп остановок внутри районов варианта")
    if len({(p["from"], p["to"]) for p in pairs}) < 5:
        raise ValueError("Нужно ≥5 различных пар")

    resolved = {}
    for name, spec in groups.items():
        ids = resolved[name] = stop_candidates(feed, spec)
        for sid in sorted(ids):
            row = feed.stops[sid]
            print(name, sid, row["stop_name"], row.get("stop_lat"), row.get("stop_lon"))

    errors = []
    outside_count = 0
    for pair in pairs:
        src, dst = pair["from"], pair["to"]
        outside = groups[dst]["district"] not in districts
        if groups[src]["district"] not in districts or outside != pair["outside"]:
            errors.append(f"{pair['id']}: проверьте районы концов пары")
        outside_count += outside
        if resolved[src] & resolved[dst]:
            errors.append(f"{pair['id']}: группы отправления и назначения пересекаются")
        for day in selected_days(cfg).values():
            n = min_transfers(day, resolved[src], resolved[dst])
            print(f"T16 {pair['id']} {day}: {n if n is not None else 'нет пути'}")
            if n is None or n < 1:
                errors.append(f"{pair['id']} {day}: нужна пара, требующая пересадки (получено {n})")

    if not outside_count:
        errors.append("Нет пары с пунктом назначения вне районов команды")
    if errors:
        raise ValueError("\n".join(errors))
