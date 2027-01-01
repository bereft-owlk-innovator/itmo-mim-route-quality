"""Общая выгрузка проблем качества данных: results/tables/qa_problems.csv."""
from rq import DEFAULT_POLICY, load_feed
from rq.qa import write_problems
from rq.qa.calendar import FEED_DATE, check_calendar
from rq.qa.frequencies import check_frequencies
from rq.qa.routes import check_routes
from rq.qa.stop_times import check_stop_times
from rq.qa.stops import check_stop_coordinates, check_stops


def main():
    feed = load_feed(DEFAULT_POLICY, "raw")
    problems = (
        check_calendar(feed, FEED_DATE)
        + check_routes(feed)
        + check_stop_coordinates(feed)
        + check_stops(feed)
        + check_frequencies(feed)
        + check_stop_times(feed)
    )
    print(write_problems(problems))


if __name__ == "__main__":
    main()
