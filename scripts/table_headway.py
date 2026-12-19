"""Раздел 9.4. Сравнение исходного расписания с одним сдвигом и с ровными интервалами."""
from rq import DEFAULT_POLICY, load_feed
from rq.headway import COLUMNS, comparison_rows
from rq.policy_compare import load_objects
from rq.tables import TABLES, write_csv


def main():
    feed = load_feed(DEFAULT_POLICY, "clean")
    print(write_csv(TABLES / "headway.csv", COLUMNS, comparison_rows(feed, load_objects())))


if __name__ == "__main__":
    main()
