"""Расчёт показателей качества остановок."""

import json
from datetime import date

from rq import DEFAULT_POLICY, load_feed
from rq.feed import ROOT
from rq.stop import (
    build_stop_graph,
    departures_to,
    expected_wait_seconds,
    reachability,
)
from rq.tables import TABLES, write_csv


COLUMNS = [
    "stop_id",
    "stop_name",
    "district",
    "target_id",
    "target_name",
    "date",
    "start_s",
    "end_s",
    "expected_wait_seconds",
    "reachability_limit_s",
    "reachability",
]


def main():
    config_path = ROOT / "config/stop_metrics.json"

    config = json.loads(
        config_path.read_text(encoding="utf-8")
    )

    day = date.fromisoformat(config["day"])

    start = config["start_s"]
    end = config["end_s"]
    limit = config["reachability_limit_s"]

    feed = load_feed(DEFAULT_POLICY)

    graph = build_stop_graph(feed, day)

    rows = []

    for origin, target in sorted(config["pairs"]):
        stop = feed.stops[origin]
        destination = feed.stops[target]

        times = departures_to(
            feed,
            origin,
            target,
            day,
        )

        wait = expected_wait_seconds(
            times,
            start,
            end,
        )

        accessibility = reachability(
            graph,
            origin,
            limit,
        )

        rows.append([
            origin,
            stop["stop_name"],
            stop.get("district"),
            target,
            destination["stop_name"],
            day.isoformat(),
            start,
            end,
            wait,
            limit,
            accessibility,
        ])

    path = write_csv(
        TABLES / "stop_metrics.csv",
        COLUMNS,
        rows,
    )

    print(path)


if __name__ == "__main__":
    main()
