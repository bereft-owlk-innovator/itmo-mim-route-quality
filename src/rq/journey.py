"""Поиск самого раннего прибытия по расписанию одной даты обслуживания."""
from __future__ import annotations

import datetime as dt
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass

from rq.gtfs_tools import Feed, StopTime
from rq.qa.calendar import CALENDAR_MODES, service_active
from rq.transfers import TransferNetwork

WALK_RADIUS_M = 300.0
WALK_SPEED_M_S = 1.25


@dataclass(frozen=True)
class Ride:
    trip_id: str
    route_id: str
    origin: str
    dest: str
    depart_s: int
    arrive_s: int
    shift_s: int = 0

    @property
    def instance(self) -> tuple[str, int]:
        return self.trip_id, self.shift_s


@dataclass(frozen=True)
class _Path:
    legs: tuple[Ride, ...]
    transfer_walk_s: tuple[int, ...] = ()

    @property
    def arrive_s(self) -> int:
        return self.legs[-1].arrive_s


@dataclass(frozen=True)
class Journey:
    """Поездка от момента выхода до прибытия, включая ожидание и переходы."""
    start_s: int
    legs: tuple[Ride, ...]
    transfer_walk_s: tuple[int, ...] = ()

    @property
    def arrive_s(self) -> int:
        return self.legs[-1].arrive_s if self.legs else self.start_s

    @property
    def duration_s(self) -> int:
        return self.arrive_s - self.start_s


class DepartureProfile:
    """Посадки, отсортированные по времени, и лучший путь в каждом суффиксе."""

    def __init__(self, paths: list[_Path]):
        self.paths = sorted(paths, key=lambda path: path.legs[0].depart_s)
        self.times = [path.legs[0].depart_s for path in self.paths]
        best = None
        self.best_suffix = []
        for path in reversed(self.paths):
            if best is None or path.arrive_s < best.arrive_s:
                best = path
            self.best_suffix.append(best)
        self.best_suffix.reverse()

    def at(self, start_s: int) -> Journey | None:
        index = bisect_left(self.times, start_s)
        if index == len(self.paths):
            return None
        path = self.best_suffix[index]
        return Journey(start_s, path.legs, path.transfer_walk_s)


@dataclass(frozen=True)
class _Continuation:
    stop_id: str
    alight_s: int
    path: _Path | None
    walk_s: int = 0

    @property
    def arrive_s(self) -> int:
        return self.path.arrive_s if self.path is not None else self.alight_s


def _arrival(row: StopTime) -> int | None:
    return row.arr if row.arr is not None else row.dep


def _departure(row: StopTime) -> int | None:
    return row.dep if row.dep is not None else row.arr


def _monotone(rows: list[StopTime]) -> bool:
    previous_seq, previous_time = -1, 0
    for row in rows:
        if row.seq <= previous_seq:
            return False
        previous_seq = row.seq
        for time in (row.arr, row.dep):
            if time is not None:
                if time < previous_time:
                    return False
                previous_time = time
    return True


class JourneyPlanner:
    """Расписание дня. Профили можно использовать для многих моментов выхода."""

    def __init__(
        self, feed: Feed, day: dt.date, *, calendar_mode: str = "spec",
        walk_radius_m: float = WALK_RADIUS_M, walk_speed_m_s: float = WALK_SPEED_M_S,
        pickup_excluded: frozenset[str] = frozenset(), drop_off_excluded: frozenset[str] = frozenset(),
    ):
        if calendar_mode not in CALENDAR_MODES:
            raise ValueError(f"Неизвестный режим календаря: {calendar_mode!r}")
        self.feed = feed
        self.transfers = TransferNetwork(feed, walk_radius_m, walk_speed_m_s)
        active = {
            service for service in {trip["service_id"] for trip in feed.trips.values()}
            if service_active(feed, service, day, calendar_mode)
        }
        stop_times = feed.stop_times
        self.no_pickup, self.no_drop_off = feed.stop_restrictions()
        self.pickup_excluded = pickup_excluded
        self.drop_off_excluded = drop_off_excluded
        active_ids = [trip_id for trip_id, trip in feed.trips.items() if trip["service_id"] in active]
        self.active_trip_count = len(active_ids)
        self.trips = {
            trip_id: stop_times[trip_id] for trip_id in active_ids
            if trip_id in stop_times and _monotone(stop_times[trip_id])
        }
        self._trip_ids_at: dict[str, list[str]] = {}
        self._shifts: dict[str, tuple[int, ...]] = {}

    def _trips_at(self, stop_id: str) -> list[str]:
        if stop_id not in self._trip_ids_at:
            self._trip_ids_at[stop_id] = [
                trip_id for trip_id, rows in self.trips.items() if any(row.stop_id == stop_id for row in rows)
            ]
        return self._trip_ids_at[stop_id]

    def _trip_shifts(self, trip_id: str) -> tuple[int, ...]:
        if not self.feed.expand_frequencies:
            return (0,)
        if trip_id not in self._shifts:
            windows = self.feed.frequencies.get(trip_id)
            first_depart = _departure(self.trips[trip_id][0])
            if not windows:
                self._shifts[trip_id] = (0,)
            elif first_depart is None:
                self._shifts[trip_id] = ()
            else:
                self._shifts[trip_id] = tuple(
                    depart - first_depart for start, end, headway in windows
                    if start is not None and end is not None and headway > 0
                    for depart in range(start, end, headway)
                )
        return self._shifts[trip_id]

    def _connection(
        self, row: StopTime, arrive_s: int, instance: tuple[str, int], route_id: str,
        downstream: dict[str, DepartureProfile], slack_s: int,
    ) -> _Continuation | None:
        best = None
        for target, link in self.transfers.from_stop(row.stop_id).items():
            profile = downstream.get(target)
            if profile is None:
                continue
            index = bisect_left(profile.times, arrive_s + link.walk_s + slack_s)
            if index == len(profile.paths):
                continue
            # При обычном переходе суффикс уже хранит самый быстрый вариант.
            suffix = profile.best_suffix[index]
            if not link.rules and suffix.legs[0].instance != instance:
                candidates = (suffix,)
            else:
                candidates = (profile.paths[i] for i in range(index, len(profile.paths)))
            for path in candidates:
                if best is not None and path.arrive_s >= best.arrive_s:
                    continue
                leg = path.legs[0]
                if leg.instance == instance:
                    continue
                minimum = link.minimum_s(instance[0], leg.trip_id, route_id, leg.route_id, slack_s)
                if minimum is not None and leg.depart_s >= arrive_s + minimum:
                    best = _Continuation(row.stop_id, arrive_s, path, link.walk_s)
        return best

    def _build_profiles(
        self, origin: str | None, dest: str, slack_s: int, downstream: dict[str, DepartureProfile] | None,
    ) -> dict[str, DepartureProfile]:
        paths: dict[str, list[_Path]] = defaultdict(list)
        if origin is not None:
            trip_ids = self._trips_at(origin)
        elif downstream is None:
            trip_ids = self._trips_at(dest)
        else:
            trip_ids = self.trips

        for trip_id in trip_ids:
            route_id = self.feed.trips[trip_id]["route_id"]
            for shift in self._trip_shifts(trip_id):
                best = None
                for row in reversed(self.trips[trip_id]):
                    arrival, departure = _arrival(row), _departure(row)
                    can_alight = (
                        arrival is not None and row.stop_id not in self.drop_off_excluded
                        and (trip_id, row.seq) not in self.no_drop_off
                    )
                    if downstream is None and row.stop_id == dest and can_alight:
                        best = _Continuation(dest, arrival + shift, None)
                        continue
                    if (
                        best is not None and departure is not None and (origin is None or row.stop_id == origin)
                        and row.stop_id not in self.pickup_excluded and (trip_id, row.seq) not in self.no_pickup
                    ):
                        ride = Ride(trip_id, route_id, row.stop_id, best.stop_id, departure + shift, best.alight_s, shift)
                        if best.path is None:
                            path = _Path((ride,))
                        else:
                            path = _Path((ride, *best.path.legs), (best.walk_s, *best.path.transfer_walk_s))
                        paths[row.stop_id].append(path)
                    if downstream is not None and can_alight and row.stop_id != dest:
                        connection = self._connection(row, arrival + shift, (trip_id, shift), route_id, downstream, slack_s)
                        if connection is not None and (best is None or connection.arrive_s < best.arrive_s):
                            best = connection
        return {stop: DepartureProfile(choices) for stop, choices in paths.items()}

    def profiles(self, origin: str, dest: str, slack_s: int, max_transfers: int = 1) -> tuple[DepartureProfile, ...]:
        """Профили для ровно 0, 1, … пересадок. Точки отправления берутся из stop_times."""
        if slack_s < 0 or max_transfers < 0:
            raise ValueError("Запас и допустимое число пересадок должны быть неотрицательными")
        if origin not in self.feed.stops or dest not in self.feed.stops:
            raise ValueError("Начальная или конечная остановка отсутствует в фиде")

        result = []
        downstream = None
        for count in range(max_transfers + 1):
            only_origin = origin if count == max_transfers else None
            downstream = self._build_profiles(only_origin, dest, slack_s, downstream)
            result.append(downstream[origin] if origin in downstream else DepartureProfile([]))
            if not downstream:
                result.extend(DepartureProfile([]) for _ in range(max_transfers - count))
                break
        return tuple(result)


def journey(
    feed: Feed | JourneyPlanner, origin: str, dest: str, t_depart: int, slack_s: int, max_transfers: int = 1,
    *, day: dt.date | None = None,
) -> Journey | None:
    """Самое раннее прибытие или None. Для сырого Feed задаётся дата через day."""
    if t_depart < 0:
        raise ValueError("Время выхода должно быть неотрицательным")
    if isinstance(feed, Feed):
        if day is None:
            raise ValueError("Для Feed нужна дата обслуживания day")
        feed = JourneyPlanner(feed, day)
    profiles = feed.profiles(origin, dest, slack_s, max_transfers)
    if origin == dest:
        return Journey(t_depart, ())
    options = (profile.at(t_depart) for profile in profiles)
    return min((option for option in options if option is not None), key=lambda option: option.arrive_s, default=None)
