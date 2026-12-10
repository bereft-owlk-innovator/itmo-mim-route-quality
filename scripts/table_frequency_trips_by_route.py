"""Сравнение рейсов по маршрутам: results/tables/frequency_trips_by_route.csv."""
from rq import DEFAULT_POLICY, load_feed
from rq.qa.frequencies import HIGH_DAILY_COUNT, compare_typical_route_days
from rq.tables import TABLES, write_csv

COLUMNS = [
    "date", "route_id", "route_name", "trips_without_expansion", "trips_with_expansion",
    "difference", "expansion_factor", "above_1000_with_expansion",
]


def main():
    feed = load_feed(DEFAULT_POLICY, "raw")
    rows = []
    for entry in compare_typical_route_days(feed):
        baseline = entry.trips_without_expansion
        expanded = entry.trips_with_expansion
        rows.append([
            entry.date.isoformat(), entry.route_id, entry.route_name, baseline, expanded,
            expanded - baseline, expanded / baseline if baseline else None,
            int(expanded > HIGH_DAILY_COUNT),
        ])
    print(write_csv(TABLES / "frequency_trips_by_route.csv", COLUMNS, rows))


if __name__ == "__main__":
    main()
