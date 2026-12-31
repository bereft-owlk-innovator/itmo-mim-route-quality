"""Длительность поездки в момент выхода и сводка по равномерной сетке."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from statistics import fmean

from rq.journey import DepartureProfile


@dataclass(frozen=True)
class TravelTimeStats:
    samples: int
    reachable: int
    mean_s: float | None
    p90_s: int | None


def travel_time_s(profile: DepartureProfile, t_depart: int) -> int | None:
    trip = profile.at(t_depart)
    return trip.duration_s if trip is not None else None


def departure_times(start_s: int, end_s: int, step_s: int) -> range:
    """Равномерная сетка выходов в полуоткрытом окне [start_s, end_s)."""
    if not 0 <= start_s < end_s or step_s <= 0:
        raise ValueError("Нужно непустое окно с неотрицательным началом и положительным шагом")
    return range(start_s, end_s, step_s)


def travel_time_stats(durations: Iterable[int | None]) -> TravelTimeStats:
    values = list(durations)
    reachable = sorted(value for value in values if value is not None)
    if not reachable:
        return TravelTimeStats(len(values), 0, None, None)
    # P90 по правилу ближайшего ранга, индексация рангов с единицы.
    rank = (9 * len(reachable) + 9) // 10
    return TravelTimeStats(len(values), len(reachable), fmean(reachable), reachable[rank - 1])
