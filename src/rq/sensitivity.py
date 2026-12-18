"""Sensitivity of direct and transfer journey choices to transfer slack."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from statistics import median

from rq.journey import Journey, JourneyPlanner

SLACK_VALUES_S = (180, 300, 420)


@dataclass(frozen=True)
class JourneyPair:
    pair_id: str
    origin: str
    destination: str


@dataclass(frozen=True)
class SensitivityRow:
    pair_id: str
    origin: str
    origin_name: str
    destination: str
    destination_name: str
    slack_s: int
    direct_median_s: int | float | None
    transfer_median_s: int | float | None
    direct_available: int
    transfer_available: int
    best_variant: str
    change_from_previous: str


def _median_duration(journey: list[Journey]) -> int | float | None:
    if not journey:
        return None
    return median(item.duration_s for item in journey)


def sensitivity_rows(
    feed,
    pairs: tuple[JourneyPair, ...],
    day: dt.date,
    *,
    start_s: int = 7 * 3600,
    end_s: int = 10 * 3600,
    step_s: int = 300,
) -> list[SensitivityRow]:
    """Compare median journey duration in [start_s, end_s) for 3/5/7-minute slack."""
    if end_s <= start_s or step_s <= 0:
        raise ValueError("Некорректное окно или шаг выборки")

    rows: list[SensitivityRow] = []
    for pair in pairs:
        previous: str | None = None
        for slack_s in SLACK_VALUES_S:
            if slack_s < 0:
                raise ValueError("Запас не может быть отрицательным")
            planner = JourneyPlanner(feed, day)
            direct_profile, transfer_profile = planner.profiles(
                pair.origin, pair.destination, slack_s
            )
            direct: list[Journey] = []
            transfer: list[Journey] = []
            for departure_s in range(start_s, end_s, step_s):
                direct_trip = direct_profile.at(departure_s)
                transfer_trip = transfer_profile.at(departure_s)
                if direct_trip is not None:
                    direct.append(direct_trip)
                if transfer_trip is not None:
                    transfer.append(transfer_trip)

            direct_median = _median_duration(direct)
            transfer_median = _median_duration(transfer)
            if direct_median is not None and (
                transfer_median is None or direct_median <= transfer_median
            ):
                best = "direct"
            elif transfer_median is not None:
                best = "transfer"
            else:
                best = "none"

            change = "unchanged" if previous is None or previous == best else f"{previous}->{best}"
            rows.append(SensitivityRow(
                pair_id=pair.pair_id,
                origin=pair.origin,
                origin_name=feed.stops[pair.origin].get("stop_name", ""),
                destination=pair.destination,
                destination_name=feed.stops[pair.destination].get("stop_name", ""),
                slack_s=slack_s,
                direct_median_s=direct_median,
                transfer_median_s=transfer_median,
                direct_available=len(direct),
                transfer_available=len(transfer),
                best_variant=best,
                change_from_previous=change,
            ))
            previous = best
    return rows
