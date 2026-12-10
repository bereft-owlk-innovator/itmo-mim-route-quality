"""Дневные профили T(t) для пяти пар остановок."""
from rq.journey_study import PROFILE_COLUMNS, PROFILE_CSV, load_study_feed, profile_rows, read_study
from rq.tables import write_csv


def main():
    study = read_study()
    feed, policy, calendar = load_study_feed()
    print(write_csv(PROFILE_CSV, PROFILE_COLUMNS, profile_rows(feed, study, policy, calendar)))


if __name__ == "__main__":
    main()
