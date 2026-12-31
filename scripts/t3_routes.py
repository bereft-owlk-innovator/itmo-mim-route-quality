"""Расчёт показателей маршрутов для пяти маршрутов, двух окон и двух типов дней."""
import datetime as dt

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import yaml

from rq import DEFAULT_POLICY, load_feed
from rq.feed import ROOT
from rq.gtfs_tools import parse_time
from rq.route import route_window_rows
from rq.tables import FIGURES, TABLES, write_csv

COLUMNS = (
    "date", "day_type", "route_id", "route_name", "direction_id", "stop_id",
    "window", "departures", "max_gap_s", "truncated_wait_s",
)


def load_objects(path=ROOT / "config" / "objects.yaml"):
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    days = {name: dt.date.fromisoformat(value) for name, value in raw["days"].items()}
    windows = {
        name: (parse_time(start), parse_time(end))
        for name, (start, end) in raw["windows"].items()
    }
    routes = tuple(str(route) for route in raw["routes"])
    return days, windows, routes


def table_rows(feed, rows):
    return [
        [
            row.date.isoformat(), row.day_type, row.route_id,
            feed.route_name(row.route_id), row.direction_id, row.stop_id, row.window,
            row.departures, row.max_gap_s, row.truncated_wait_s,
        ]
        for row in rows
    ]


def write_figure(feed, rows, path=FIGURES / "route_metrics.png"):
    route_ids = sorted({row.route_id for row in rows})
    labels = [feed.route_name(route_id) for route_id in route_ids]
    categories = [
        ("weekday", "morning_peak", "Будний · 07–10"),
        ("weekday", "midday", "Будний · 11–15"),
        ("weekend", "morning_peak", "Выходной · 07–10"),
        ("weekend", "midday", "Выходной · 11–15"),
    ]
    values = []
    for route_id in route_ids:
        route_values = []
        for day_type, window, _ in categories:
            waits = [
                row.truncated_wait_s
                for row in rows
                if row.route_id == route_id
                and row.day_type == day_type
                and row.window == window
            ]
            route_values.append(sum(waits) / len(waits) if waits else 0)
        values.append(route_values)

    fig, ax = plt.subplots(figsize=(11, 6))
    width = 0.18
    x = range(len(route_ids))
    for index, (_, _, category) in enumerate(categories):
        ax.bar(
            [position + (index - 1.5) * width for position in x],
            [route_values[index] for route_values in values],
            width=width,
            label=category,
        )
    ax.set_xticks(list(x))
    ax.set_xticklabels([f"№ {label}" for label in labels])
    ax.set_xlabel("Маршрут")
    ax.set_ylabel("Среднее усечённое ожидание W по направлениям, с")
    ax.set_title("Показатели маршрутов в двух окнах и двух типах дней")
    ax.legend(frameon=False, ncol=2)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=300, metadata={"Software": None})
    plt.close(fig)
    return path


def main():
    feed = load_feed(DEFAULT_POLICY, "clean")
    days, windows, routes = load_objects()
    rows = route_window_rows(feed, days, windows, routes)
    print(write_csv(TABLES / "route_metrics.csv", COLUMNS, table_rows(feed, rows)))
    print(write_figure(feed, rows))


if __name__ == "__main__":
    main()
