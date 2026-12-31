"""Малое согласованное и несогласованное расписание для проверки T(t)."""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from tempfile import TemporaryDirectory

from rq import DEFAULT_POLICY, load_feed
from rq.gtfs_tools import format_time
from rq.journey import JourneyPlanner
from rq.journey_metrics import departure_times, travel_time_s, travel_time_stats
from rq.tables import write_csv

MINUTE = 60
SAMPLES = departure_times((7 * 60 + 50) * MINUTE, (8 * 60 + 30) * MINUTE, 10 * MINUTE)
SCENARIOS = (
    ("coordinated", 0, (35, 25, 35, 25)),
    ("missed", -1, (54, 44, 54, 44)),
)
SYNTHETIC_COLUMNS = (
    "scenario", "expected_times_s", "measured_times_s", "expected_mean_s", "mean_s", "expected_p90_s", "p90_s",
)


def sample_connection(path: Path, shift_minutes: int) -> list[int | None]:
    """Рейсы A идут до X 10 минут. Рейсы B идут ещё 10 минут с шагом 20 минут."""
    path.mkdir(exist_ok=True)
    a = [("a0", "A", "O", "X", 480), ("a1", "A", "O", "X", 500)]
    b = [(f"b{i}", "B", "X", "D", start + shift_minutes) for i, start in enumerate((495, 515, 535))]
    write_csv(path / "stops.txt", ("stop_id",), (("O",), ("X",), ("D",)))
    write_csv(path / "routes.txt", ("route_id",), (("A",), ("B",)))
    write_csv(path / "trips.txt", ("trip_id", "route_id", "service_id"), (
        (trip, route, "service") for trip, route, _, _, _ in a + b
    ))
    write_csv(path / "calendar_dates.txt", ("service_id", "date", "exception_type"), (("service", "20261208", "1"),))
    write_csv(path / "stop_times.txt", ("trip_id", "stop_sequence", "stop_id", "arrival_time", "departure_time"), (
        (trip, seq, stop, format_time(time * MINUTE), format_time(time * MINUTE))
        for trip, _, origin, dest, start in a + b
        for seq, (stop, time) in enumerate(((origin, start), (dest, start + 10)))
    ))
    feed = load_feed(DEFAULT_POLICY, path)
    _, transfer = JourneyPlanner(feed, dt.date(2026, 12, 8)).profiles("O", "D", 5 * MINUTE)
    return [travel_time_s(transfer, t) for t in SAMPLES]


def synthetic_rows():
    with TemporaryDirectory() as workdir:
        for name, shift, minutes in SCENARIOS:
            expected = [value * MINUTE for value in minutes]
            measured = sample_connection(Path(workdir) / name, shift)
            stats = travel_time_stats(measured)
            yield (
                name, " ".join(map(str, expected)), " ".join(map(str, measured)),
                sum(expected) / len(expected), stats.mean_s, max(expected), stats.p90_s,
            )
