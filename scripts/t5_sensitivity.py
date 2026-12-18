"""Sensitivity of journey options to 3/5/7-minute transfer slack."""
import datetime as dt

import yaml

from rq import DEFAULT_POLICY, load_feed
from rq.feed import ROOT
from rq.sensitivity import JourneyPair, sensitivity_rows
from rq.tables import TABLES, write_csv

COLUMNS = (
    "pair_id", "origin_stop_id", "origin_stop_name", "destination_stop_id",
    "destination_stop_name", "slack_s", "direct_median_s", "transfer_median_s",
    "direct_available", "transfer_available", "best_variant", "change_from_previous",
)


def load_pairs(path=ROOT / "config" / "objects.yaml") -> tuple[JourneyPair, ...]:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return tuple(
        JourneyPair(str(pair["pair_id"]), str(pair["origin"]), str(pair["destination"]))
        for pair in raw["journey_pairs"]
    )


def table_rows(rows):
    return [
        [
            row.pair_id, row.origin, row.origin_name, row.destination, row.destination_name,
            row.slack_s, row.direct_median_s, row.transfer_median_s,
            row.direct_available, row.transfer_available, row.best_variant,
            row.change_from_previous,
        ]
        for row in rows
    ]


def main():
    feed = load_feed(DEFAULT_POLICY, "clean")
    with open(ROOT / "config" / "objects.yaml", encoding="utf-8") as f:
        day = dt.date.fromisoformat(yaml.safe_load(f)["days"]["weekday"])
    rows = sensitivity_rows(feed, load_pairs(), day)
    print(write_csv(TABLES / "t5_sensitivity.csv", COLUMNS, table_rows(rows)))


if __name__ == "__main__":
    main()
