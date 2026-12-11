"""Общая выгрузка проблем качества данных: results/tables/qa_problems.csv."""
from rq import DEFAULT_POLICY, load_feed
from rq.qa import write_problems
from rq.qa.calendar import FEED_DATE, check_calendar
from rq.qa.routes import check_routes
from rq.qa.stops import check_stops, check_stop_coordinates


def main():
    feed = load_feed(DEFAULT_POLICY)
    problems = check_calendar(feed, FEED_DATE)
    problems.extend(check_routes(feed))
    problems.extend(check_stop_coordinates(feed))
    problems.extend(check_stops(feed))

    print(write_problems(problems))


if __name__ == "__main__":
    main()
