import datetime as dt

from rq import DEFAULT_POLICY, load_feed
from rq.tables import write_csv

DAY = dt.date(2026, 12, 8)
STOPS = {
    "O": (60.00, 30.00),
    "X": (60.01, 30.00),
    "Y": (60.011, 30.00),  # примерно 111 м от X
    "Z": (60.02, 30.00),
    "D": (60.03, 30.00),
}


def make_feed(path, rides, *, transfers=(), restrictions=None, parent=None, inactive=()):
    path.mkdir()
    parent = parent or {}
    restrictions = restrictions or {}
    write_csv(path / "stops.txt", ("stop_id", "stop_name", "stop_lat", "stop_lon", "parent_station"), (
        (stop, stop, *coords, parent.get(stop)) for stop, coords in STOPS.items()
    ))
    write_csv(path / "routes.txt", ("route_id", "route_short_name"), ((name, name) for name, _ in rides))
    write_csv(
        path / "trips.txt", ("trip_id", "route_id", "service_id"),
        ((name, name, "OTHER" if name in inactive else "DAY") for name, _ in rides),
    )
    write_csv(path / "calendar_dates.txt", ("service_id", "date", "exception_type"), (
        ("DAY", "20261208", "1"), ("OTHER", "20261209", "1"),
    ))
    write_csv(
        path / "stop_times.txt",
        ("trip_id", "stop_sequence", "stop_id", "arrival_time", "departure_time", "pickup_type", "drop_off_type"),
        (
            (name, seq, stop, time, time, *restrictions.get((name, stop), ("", "")))
            for name, rows in rides for seq, (stop, time) in enumerate(rows)
        ),
    )
    if transfers:
        write_csv(path / "transfers.txt", (
            "from_stop_id", "to_stop_id", "transfer_type", "min_transfer_time",
            "from_route_id", "to_route_id", "from_trip_id", "to_trip_id",
        ), transfers)
    return load_feed(DEFAULT_POLICY, path)
