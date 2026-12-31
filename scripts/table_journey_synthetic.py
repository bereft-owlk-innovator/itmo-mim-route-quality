"""Ожидаемые и измеренные значения для контрольных поездок."""
from rq.journey_examples import SYNTHETIC_COLUMNS, synthetic_rows
from rq.tables import TABLES, write_csv


def main():
    print(write_csv(TABLES / "journey_synthetic.csv", SYNTHETIC_COLUMNS, synthetic_rows()))


if __name__ == "__main__":
    main()
