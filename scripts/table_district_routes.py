"""Показатели пяти маршрутов команды на опорных остановках в её районах."""
from rq import DEFAULT_POLICY, load_feed
from rq.objects import load_objects, selected_days, selected_routes, selected_windows
from rq.route import route_window_rows
from rq.tables import TABLES, write_csv

COLUMNS = (
    "date", "day_type", "route_id", "route_name", "direction_id", "stop_id", "district",
    "window", "departures", "max_gap_s", "truncated_wait_s",
)


def main():
    cfg = load_objects()
    feed = load_feed(DEFAULT_POLICY)
    routes = selected_routes(feed, cfg, "district_routes")
    metrics = route_window_rows(feed, selected_days(cfg), selected_windows(cfg), routes)
    rows = []
    for m in metrics:
        district = feed.stop_district(m.stop_id)
        if district not in cfg["districts"]:
            raise ValueError(f"Маршрут {m.route_id}: опорная остановка {m.stop_id} вне районов команды")
        rows.append((
            m.date.isoformat(), m.day_type, m.route_id, feed.route_name(m.route_id),
            m.direction_id, m.stop_id, district, m.window, m.departures, m.max_gap_s, m.truncated_wait_s,
        ))
    print(write_csv(TABLES / "district_routes.csv", COLUMNS, rows))


if __name__ == "__main__":
    main()
