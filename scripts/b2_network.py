"""Расчёт показателей качества обслуживания всей сети.

Запуск из корня проекта:
    uv run python scripts/b2_network.py

Результат:
    results/tables/b2_network.csv
"""

from rq import DEFAULT_POLICY, load_feed
from rq.network_wait import collect_times, summarize
from rq.policy_compare import load_objects
from rq.tables import TABLES, write_csv


COLUMNS = [
    "date",
    "window",
    "start_s",
    "end_s",
    "level",
    "district",
    "stops",
    "stop_directions",
    "empty_directions",
    "wait_s",
]


def main():
    objects = load_objects()

    feed = load_feed(
        DEFAULT_POLICY,
        "clean",
    )

    rows = []

    for day in objects.days.values():

        # Собираем расписание один раз
        # для каждого дня обслуживания.
        times = collect_times(feed, day)

        for window, (start, end) in objects.windows.items():

            results = summarize(
                times,
                feed.stops,
                start,
                end,
            )

            for row in results:
                rows.append([
                    day,
                    window,
                    start,
                    end,
                    *row,
                ])

    path = write_csv(
        TABLES / "b2_network.csv",
        COLUMNS,
        rows,
    )

    print(path)


if __name__ == "__main__":
    main()
