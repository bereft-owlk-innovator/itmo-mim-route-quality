"""Сводка прямых вариантов и поездок с одной пересадкой по двум окнам."""
from rq.journey_study import COMPARISON_COLUMNS, COMPARISON_CSV, comparison_rows, read_profiles, read_study
from rq.tables import write_csv


def main():
    print(write_csv(COMPARISON_CSV, COMPARISON_COLUMNS, comparison_rows(read_study(), read_profiles())))


if __name__ == "__main__":
    main()
