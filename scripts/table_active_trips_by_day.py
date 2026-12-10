"""Число действующих рейсов по дням ±14 от даты фида: results/tables/active_trips_by_day.csv."""
from rq import DEFAULT_POLICY, load_feed
from rq.qa.calendar import FEED_DATE, active_trips_by_day, pick_typical_days
from rq.tables import TABLES, write_csv

COLUMNS = ["date", "weekday", "selected", "trips_spec", "routes_spec", "trips_ignore_end_date", "routes_ignore_end_date"]


def main():
    feed = load_feed(DEFAULT_POLICY, "raw")
    spec = active_trips_by_day(feed, FEED_DATE, mode="spec")
    relaxed = active_trips_by_day(feed, FEED_DATE, mode="ignore_end_date")
    weekday, weekend = pick_typical_days(feed, relaxed, FEED_DATE)
    selected = {weekday: "weekday", weekend: "weekend"}
    rows = [
        [a.date.isoformat(), a.date.isoweekday(), selected.get(a.date, ""), a.trips, a.routes, b.trips, b.routes]
        for a, b in zip(spec, relaxed)
    ]
    print(write_csv(TABLES / "active_trips_by_day.csv", COLUMNS, rows))


if __name__ == "__main__":
    main()
