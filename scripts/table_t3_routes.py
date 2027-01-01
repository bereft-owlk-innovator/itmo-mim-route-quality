from rq.feed import load_feed
from rq.gtfs_tools import format_time
from rq.objects import load_objects, selected_days, selected_routes, selected_windows
from rq.policy import DEFAULT_POLICY
from rq.route import direction_series, route_metrics
from rq.tables import TABLES, write_csv

CSV = TABLES / "t3_routes.csv"
COLUMNS = (
    "policy_stage", "frequencies_policy", "day_type", "service_date", "window",
    "start_s", "start_hms", "end_s", "end_hms", "route_id", "route_name",
    "direction_id", "stop_id", "stop_name", "departures", "max_gap_s",
    "truncated_wait_s",
)


def main():
    cfg = load_objects()
    policy = DEFAULT_POLICY
    feed = load_feed(policy, "clean")
    days = selected_days(cfg)
    windows = selected_windows(cfg)
    for kind, day in days.items():
        if not feed.active_trips(day):
            raise ValueError(f"{kind} {day}: в clean нет действующих рейсов; сверьте T07")

    routes = selected_routes(feed, cfg)
    series = direction_series(feed, days, windows, routes)
    rows = []
    for (rid, direction, sid), by_day in sorted(series.items()):
        for kind, day in sorted(days.items()):
            for window, (start, end) in sorted(windows.items()):
                m = route_metrics(by_day.get(kind, ()), start, end)
                rows.append((
                    cfg["policy_stage"], policy.frequencies, kind, day.isoformat(), window,
                    start, format_time(start), end, format_time(end),
                    rid, feed.route_name(rid), direction, sid, feed.stops[sid]["stop_name"],
                    m.departures, m.max_gap_s, m.truncated_wait_s,
                ))
    write_csv(CSV, COLUMNS, rows)


if __name__ == "__main__":
    main()
