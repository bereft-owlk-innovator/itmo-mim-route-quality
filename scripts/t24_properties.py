"""Проверка свойств показателей маршрутов и остановок.

Запуск:
    uv run python scripts/t24_properties.py

Результат:
    results/tables/t24_properties.csv
"""

import json
from datetime import date

import networkx as nx

from rq import DEFAULT_POLICY, load_feed
from rq.feed import ROOT
from rq.policy_compare import load_objects
from rq.route import direction_series, route_metrics
from rq.stop import (
    build_stop_graph,
    departures_to,
    expected_wait_seconds,
    reachability,
)
from rq.tables import TABLES, write_csv


def main():
    feed = load_feed(DEFAULT_POLICY, "clean")

    objects = load_objects()

    series = direction_series(
        feed,
        objects.days,
        objects.windows,
        set(objects.routes),
    )

    rows = []

    # Сдвиг на один час.
    delta = 3600

    def check(key, metric, before, shifted, extra):
        """Проверка свойств и сохранение результатов."""

        if before is None or extra is None:
            raise ValueError(
                f"Нет полного наблюдения для {key}, {metric}"
            )

        shift_ok = shifted == before

        if metric == "N":
            extra_ok = extra == before + 1
        else:
            extra_ok = extra <= before

        passed = shift_ok and extra_ok

        rows.append([
            key,
            metric,
            before,
            shifted,
            extra,
            int(passed),
        ])

    # --------------------------------------------------
    # Показатели маршрутов (T13)
    # --------------------------------------------------

    for (route_id, direction, stop), days in sorted(
        series.items()
    ):
        for kind, day in objects.days.items():
            times = days.get(kind, [])

            for window, (start, end) in objects.windows.items():
                key = (
                    f"{route_id}/{direction}/{stop}/"
                    f"{day}/{window}"
                )

                # Исходное расписание.
                base = route_metrics(
                    times,
                    start,
                    end,
                )

                # Совместный сдвиг расписания и окна.
                shifted = route_metrics(
                    [t + delta for t in times],
                    start + delta,
                    end + delta,
                )

                # Добавление отправления в середину окна.
                midpoint = (start + end) // 2

                extra = route_metrics(
                    [*times, midpoint],
                    start,
                    end,
                )

                metrics = (
                    ("N", "departures"),
                    ("G", "max_gap_s"),
                    ("W_route", "truncated_wait_s"),
                )

                for name, field in metrics:
                    check(
                        key,
                        name,
                        getattr(base, field),
                        getattr(shifted, field),
                        getattr(extra, field),
                    )

    # --------------------------------------------------
    # Показатели остановок (T14)
    # --------------------------------------------------

    config_path = ROOT / "config/stop_metrics.json"

    config = json.loads(
        config_path.read_text(encoding="utf-8")
    )

    day = date.fromisoformat(config["day"])

    start = config["start_s"]
    end = config["end_s"]

    limit = config["reachability_limit_s"]

    graph = build_stop_graph(feed, day)

    # Взаимно однозначное переименование вершин.
    mapping = {
        node: f"id_{i}"
        for i, node in enumerate(sorted(graph))
    }

    renamed = nx.relabel_nodes(
        graph,
        mapping,
    )

    for origin, target in config["pairs"]:
        times = departures_to(
            feed,
            origin,
            target,
            day,
        )

        key = f"{origin}/{target}/{day}"

        # Исходное математическое ожидание.
        base_wait = expected_wait_seconds(
            times,
            start,
            end,
        )

        # Сдвиг расписания и окна.
        shifted_wait = expected_wait_seconds(
            [t + delta for t in times],
            start + delta,
            end + delta,
        )

        # Добавление отправления.
        midpoint = (start + end) // 2

        extra_wait = expected_wait_seconds(
            [*times, midpoint],
            start,
            end,
        )

        check(
            key,
            "W_stop",
            base_wait,
            shifted_wait,
            extra_wait,
        )

        # Проверка инвариантности достижимости.
        base_reachability = reachability(
            graph,
            origin,
            limit,
        )

        renamed_reachability = reachability(
            renamed,
            mapping[origin],
            limit,
        )

        passed = (
            base_reachability is not None
            and base_reachability == renamed_reachability
        )

        rows.append([
            key,
            "A",
            base_reachability,
            renamed_reachability,
            None,
            int(passed),
        ])

    # --------------------------------------------------
    # Сохранение результатов
    # --------------------------------------------------

    columns = [
        "object",
        "metric",
        "base",
        "shift_or_relabel",
        "extra_departure",
        "passed",
    ]

    path = write_csv(
        TABLES / "t24_properties.csv",
        columns,
        rows,
    )

    if not rows or not all(row[-1] for row in rows):
        raise ValueError(
            f"Проверка не пройдена, см. {path}"
        )

    print(path)
    print(f"Проверено строк: {len(rows)}")


if __name__ == "__main__":
    main()
