"""Таблица раздела 5 и сопоставимая выборка для проверки политик."""
from __future__ import annotations

import warnings

from rq.gtfs_tools import format_time
from rq.objects import selected_days, selected_routes, selected_windows
from rq.route import route_window_rows
from rq.tables import write_csv

COLUMNS = (
    "date", "day_type", "route_id", "route_name", "direction_id", "stop_id",
    "window", "departures", "max_gap_s", "truncated_wait_s",
)
DETAILS = ("stop_name", "district", "window_start_hms", "window_end_hms", "departures_per_hour")


def service_days(feed, cfg):
    """Сначала проверяем весь календарь, чтобы отличить отсутствие даты от пустого окна."""
    days = selected_days(cfg, require_weekend=False)
    if not feed.active_trips(days["weekday"]):
        raise ValueError(f"В будний день {days['weekday']} нет действующих рейсов")
    if "weekend" in days and not feed.active_trips(days["weekend"]):
        weekend = days.pop("weekend")
        warnings.warn(f"На {weekend} в фиде нет рейсов, пропускаем выходной", stacklevel=2)
    return days


def write_route_table(feed, cfg, path, *, comparison=False):
    """Основная выборка — районы команды. Для сравнения сохраняем прежнюю схему CSV."""
    routes = selected_routes(feed, cfg, "routes" if comparison else "district_routes")
    windows = selected_windows(cfg)
    metrics = route_window_rows(feed, service_days(feed, cfg), windows, routes)
    rows = []
    for m in metrics:
        row = (
            m.date.isoformat(), m.day_type, m.route_id, feed.route_name(m.route_id),
            m.direction_id, m.stop_id, m.window, m.departures, m.max_gap_s, m.truncated_wait_s,
        )
        if not comparison:
            district = feed.stop_district(m.stop_id)
            if district not in cfg["districts"]:
                raise ValueError(f"Маршрут {m.route_id}: остановка {m.stop_id} вне районов команды")
            start, end = windows[m.window]
            row += (
                feed.stops[m.stop_id]["stop_name"], district, format_time(start), format_time(end),
                m.departures * 3600 / (end - start),
            )
        rows.append(row)
    return write_csv(path, COLUMNS if comparison else COLUMNS + DETAILS, rows)
