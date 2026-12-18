"""Генераторы малых GTFS-фидов для проверки расчётов."""
from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Sequence
from pathlib import Path

from rq.gtfs_tools import Feed, format_time
from rq.policy import DEFAULT_POLICY, Policy
from rq.tables import write_csv

REGULAR_MINUTES = (5, 15, 25, 35, 45, 55)
PAIRS_MINUTES = (5, 6, 25, 26, 45, 46)
GAP_MINUTES = (5, 10, 15, 45, 50, 55)
TRAIN_MINUTES = (5, 6, 7, 25, 26, 27, 45, 46, 47)


def _minutes_to_seconds(minutes: Iterable[int]) -> tuple[int, ...]:
    values = tuple(int(value) * 60 for value in minutes)
    if any(value < 0 for value in values):
        raise ValueError("Время отправления должно быть неотрицательным")
    return values


def regular_schedule(minutes: Iterable[int] = REGULAR_MINUTES) -> tuple[int, ...]:
    """Строго регулярное расписание в секундах от начала суток."""
    return _minutes_to_seconds(minutes)


def paired_schedule(minutes: Iterable[int] = PAIRS_MINUTES) -> tuple[int, ...]:
    """Рейсы идут попарно."""
    return _minutes_to_seconds(minutes)


def gap_schedule(minutes: Iterable[int] = GAP_MINUTES) -> tuple[int, ...]:
    """Расписание с одним большим провалом."""
    return _minutes_to_seconds(minutes)


def train_schedule(minutes: Iterable[int] = TRAIN_MINUTES) -> tuple[int, ...]:
    """Паровозик: небольшие кластеры рейсов перед длинными промежутками."""
    return _minutes_to_seconds(minutes)


def aligned_transfer_schedule(
    inbound_arrival_s: int = 8 * 3600 + 10 * 60,
    outbound_departure_s: int = 8 * 3600 + 12 * 60,
) -> tuple[int, int]:
    """Согласованная пересадка: 2 минуты от прибытия до отправления."""
    if outbound_departure_s < inbound_arrival_s:
        raise ValueError("Отправление не может быть раньше прибытия")
    return inbound_arrival_s, outbound_departure_s


def misaligned_transfer_schedule(
    inbound_arrival_s: int = 8 * 3600 + 10 * 60,
    outbound_departure_s: int = 8 * 3600 + 17 * 60,
) -> tuple[int, int]:
    """Несогласованная пересадка: 7 минут от прибытия до отправления."""
    if outbound_departure_s < inbound_arrival_s:
        raise ValueError("Отправление не может быть раньше прибытия")
    return inbound_arrival_s, outbound_departure_s


def _make_feed(
    path: str | Path,
    rides: Sequence[tuple[str, str, Sequence[tuple[str, int]]]],
    *,
    transfers: Iterable[Sequence] = (),
    policy: Policy = DEFAULT_POLICY,
    service_dates: Iterable[str | dt.date] = ("20261208", "20261212"),
) -> Feed:
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    stops = (
        ("O", "O", 60.00, 30.00),
        ("X", "X", 60.01, 30.00),
        ("Y", "Y", 60.011, 30.00),
        ("Z", "Z", 60.02, 30.00),
        ("D", "D", 60.03, 30.00),
    )
    write_csv(path / "stops.txt", ("stop_id", "stop_name", "stop_lat", "stop_lon"), stops)
    routes = sorted({(route_id, route_id) for _, route_id, _ in rides})
    write_csv(path / "routes.txt", ("route_id", "route_short_name"), routes)
    write_csv(
        path / "trips.txt",
        ("trip_id", "route_id", "service_id", "direction_id"),
        ((trip_id, route_id, "DAY", "0") for trip_id, route_id, _ in rides),
    )
    dates = tuple(
        value.strftime("%Y%m%d") if isinstance(value, dt.date) else str(value)
        for value in service_dates
    )
    write_csv(
        path / "calendar_dates.txt",
        ("service_id", "date", "exception_type"),
        (("DAY", date, "1") for date in dates),
    )
    write_csv(
        path / "stop_times.txt",
        ("trip_id", "stop_sequence", "stop_id", "arrival_time", "departure_time", "pickup_type", "drop_off_type"),
        (
            (trip_id, seq, stop_id, format_time(time), format_time(time), "0", "0")
            for trip_id, _, rows in rides
            for seq, (stop_id, time) in enumerate(rows, start=1)
        ),
    )
    transfer_rows = tuple(transfers)
    transfer_path = path / "transfers.txt"
    if transfer_rows:
        write_csv(
            transfer_path,
            ("from_stop_id", "to_stop_id", "transfer_type", "min_transfer_time", "from_route_id", "to_route_id", "from_trip_id", "to_trip_id"),
            transfer_rows,
        )
    elif transfer_path.exists():
        transfer_path.unlink()
    return Feed(path, expand_frequencies=policy.frequencies == "expand_frequencies")


def make_regular_feed(
    path: str | Path,
    *,
    policy: Policy = DEFAULT_POLICY,
    service_dates: Iterable[str | dt.date] = ("20261208", "20261212"),
) -> Feed:
    rides = tuple(
        (f"R1_{index}", "R1", (("O", depart), ("D", depart + 20 * 60)))
        for index, depart in enumerate(regular_schedule())
    )
    return _make_feed(path, rides, policy=policy, service_dates=service_dates)


def make_paired_feed(
    path: str | Path,
    *,
    policy: Policy = DEFAULT_POLICY,
    service_dates: Iterable[str | dt.date] = ("20261208", "20261212"),
) -> Feed:
    rides = tuple(
        (f"R1_{index}", "R1", (("O", depart), ("D", depart + 20 * 60)))
        for index, depart in enumerate(paired_schedule())
    )
    return _make_feed(path, rides, policy=policy, service_dates=service_dates)


def make_gap_feed(
    path: str | Path,
    *,
    policy: Policy = DEFAULT_POLICY,
    service_dates: Iterable[str | dt.date] = ("20261208", "20261212"),
) -> Feed:
    rides = tuple(
        (f"R1_{index}", "R1", (("O", depart), ("D", depart + 20 * 60)))
        for index, depart in enumerate(gap_schedule())
    )
    return _make_feed(path, rides, policy=policy, service_dates=service_dates)


def make_train_feed(
    path: str | Path,
    *,
    policy: Policy = DEFAULT_POLICY,
    service_dates: Iterable[str | dt.date] = ("20261208", "20261212"),
) -> Feed:
    rides = tuple(
        (f"R1_{index}", "R1", (("O", depart), ("D", depart + 20 * 60)))
        for index, depart in enumerate(train_schedule())
    )
    return _make_feed(path, rides, policy=policy, service_dates=service_dates)


def make_aligned_transfer_feed(
    path: str | Path,
    *,
    policy: Policy = DEFAULT_POLICY,
    service_dates: Iterable[str | dt.date] = ("20261208", "20261212"),
) -> Feed:
    arrival, departure = aligned_transfer_schedule()
    rides = (
        ("A", "RA", (("O", 8 * 3600), ("X", arrival))),
        ("B", "RB", (("X", departure), ("D", departure + 8 * 60))),
    )
    return _make_feed(
        path,
        rides,
        transfers=(("X", "X", "2", "120", "RA", "RB", "A", "B"),),
        policy=policy,
        service_dates=service_dates,
    )


def make_misaligned_transfer_feed(
    path: str | Path,
    *,
    policy: Policy = DEFAULT_POLICY,
    service_dates: Iterable[str | dt.date] = ("20261208", "20261212"),
) -> Feed:
    arrival, departure = misaligned_transfer_schedule()
    rides = (
        ("A", "RA", (("O", 8 * 3600), ("X", arrival))),
        ("B", "RB", (("X", departure), ("D", departure + 8 * 60))),
    )
    return _make_feed(
        path,
        rides,
        transfers=(("X", "X", "2", "420", "RA", "RB", "A", "B"),),
        policy=policy,
        service_dates=service_dates,
    )


def make_synthetic_feed(
    path: str | Path,
    scenario: str,
    *,
    policy: Policy = DEFAULT_POLICY,
    service_dates: Iterable[str | dt.date] = ("20261208", "20261212"),
) -> Feed:
    builders = {
        "regular": make_regular_feed,
        "pairs": make_paired_feed,
        "gap": make_gap_feed,
        "train": make_train_feed,
        "aligned_transfer": make_aligned_transfer_feed,
        "misaligned_transfer": make_misaligned_transfer_feed,
    }
    if scenario not in builders:
        raise ValueError(f"Неизвестный синтетический сценарий: {scenario!r}")
    return builders[scenario](path, policy=policy, service_dates=service_dates)


# Русские и короткие имена сохраняют удобство для скрытых проверок и скриптов.
regular = regular_schedule
pairs = paired_schedule
gap = gap_schedule
train = train_schedule
aligned_transfer = aligned_transfer_schedule
misaligned_transfer = misaligned_transfer_schedule
make_regular_schedule = make_regular_feed
make_pairs_schedule = make_paired_feed
make_gap_schedule = make_gap_feed
make_train_schedule = make_train_feed
make_aligned_transfer_schedule = make_aligned_transfer_feed
make_misaligned_transfer_schedule = make_misaligned_transfer_feed
