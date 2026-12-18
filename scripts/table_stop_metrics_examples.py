"""Проверка показателей на искусственных расписаниях."""

from rq.stop import expected_wait_seconds
from rq.tables import TABLES, write_csv


CASES = [
    ("regular", [0, 600, 1200], 300),
    ("bunched", [0, 60, 1200], 543),
    ("coincident", [0, 600, 600, 1200], 300),
    ("empty", [], None),
    ("single", [1200], 600),
]


def main():
    rows = []

    for name, times, expected in CASES:
        actual = expected_wait_seconds(
            times,
            0,
            1200,
        )

        rows.append([
            name,
            ";".join(map(str, times)),
            0,
            1200,
            expected,
            actual,
        ])

    path = write_csv(
        TABLES / "stop_metric_examples.csv",
        [
            "case",
            "departures_s",
            "start_s",
            "end_s",
            "expected_s",
            "actual_s",
        ],
        rows,
    )

    print(path)


if __name__ == "__main__":
    main()
