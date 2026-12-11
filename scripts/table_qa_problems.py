"""Общая выгрузка проблем качества данных: results/tables/qa_problems.csv."""
from rq import DEFAULT_POLICY, load_feed
from rq.qa import write_problems
from rq.qa.calendar import FEED_DATE, check_calendar
from rq.qa.frequencies import check_frequencies


def main():
    feed = load_feed(DEFAULT_POLICY, "raw")
    problems = check_calendar(feed, FEED_DATE) + check_frequencies(feed)
    print(write_problems(problems))


if __name__ == "__main__":
    main()
