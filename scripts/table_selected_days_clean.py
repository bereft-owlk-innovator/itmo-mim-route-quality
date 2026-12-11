"""Рейсы в выбранные будний и выходной день до и после очистки: results/tables/selected_days_clean.csv."""
from rq import DEFAULT_POLICY, load_feed
from rq.qa.calendar import FEED_DATE, active_trips_by_day, pick_typical_days
from rq.tables import TABLES, write_csv

COLUMNS = ["day_type", "date", "trips_raw", "routes_raw", "trips_clean", "routes_clean"]


def main():
    raw_feed = load_feed(DEFAULT_POLICY, "raw")
    raw = active_trips_by_day(raw_feed, FEED_DATE, mode="ignore_end_date")
    clean = active_trips_by_day(load_feed(DEFAULT_POLICY, "clean"), FEED_DATE)
    weekday, weekend = pick_typical_days(raw_feed, raw, FEED_DATE)
    clean_by_date = {a.date: a for a in clean}
    rows = []
    for day_type, day in (("weekday", weekday), ("weekend", weekend)):
        a, b = next(a for a in raw if a.date == day), clean_by_date[day]
        rows.append([day_type, day.isoformat(), a.trips, a.routes, b.trips, b.routes])
    print(write_csv(TABLES / "selected_days_clean.csv", COLUMNS, rows))


if __name__ == "__main__":
    main()
