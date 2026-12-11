"""Минимальный загрузчик расписаний в формате GTFS. Только стандартная библиотека Python 3.10+.

Пример:
    from gtfs_tools import Feed
    feed = Feed("data/feed.zip")
    day = feed.parse_date("2026-11-16")
    for dep in feed.departures("1234", day)[:10]:
        print(dep)

Время в GTFS может быть больше 24:00:00 для рейсов после полуночи.
Здесь оно хранится в секундах от полуночи даты обслуживания и не обрезается.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import NamedTuple
from rq.districts import Districts


def parse_time(value: str) -> int | None:
    """'25:07:30' -> 90450 секунд. Пустая строка -> None."""
    value = (value or "").strip()
    if not value:
        return None
    h, m, s = (int(part) for part in value.split(":"))
    return h * 3600 + m * 60 + s


def format_time(seconds: int | float | None) -> str:
    if seconds is None:
        return "--:--"
    seconds = int(round(seconds))
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


class StopTime(NamedTuple):
    stop_id: str
    seq: int
    arr: int | None      # секунды от полуночи даты обслуживания
    dep: int | None


@dataclass(frozen=True)
class Departure:
    time: int            # секунды от полуночи даты обслуживания
    route_id: str
    route_name: str
    trip_id: str
    direction_id: str
    headsign: str
    stop_sequence: int

    def __str__(self) -> str:
        return f"{format_time(self.time)}  {self.route_name:>6}  dir={self.direction_id or '-'}  {self.headsign}"


class Feed:
    """Читает GTFS из zip-архива или распакованной папки.

    Загрузчик следует спецификации GTFS буквально и ничего не исправляет:
    календарь читается как есть, а рейс с записями в frequencies.txt считается
    шаблоном и размножается с указанным интервалом.
    Настоящие фиды не всегда соответствуют спецификации. Проверять данные
    и при необходимости менять этот код — часть вашей работы.

    expand_frequencies=False отключает размножение рейсов по frequencies.txt.
    """

    def __init__(self, path: str | Path, expand_frequencies: bool = True):
        self.path = Path(path)
        self.expand_frequencies = expand_frequencies
        self.stops = {r["stop_id"]: r for r in self._read("stops.txt")}

        d = Districts.load()
        for _, stop in self.stops.items():
            stop.update(district=d.for_stop(stop)[0])

        self.routes = {r["route_id"]: r for r in self._read("routes.txt")}
        self.trips = {r["trip_id"]: r for r in self._read("trips.txt")}
        self.calendar = {r["service_id"]: r for r in self._read("calendar.txt", required=False)}
        self.calendar_dates = defaultdict(dict)
        for r in self._read("calendar_dates.txt", required=False):
            self.calendar_dates[r["service_id"]][r["date"]] = r["exception_type"]
        self._stop_times = None

    def stop_district(self, stop_id): return self.stops[stop_id]['district']

    def write_stops_csv(self, name: str):
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        fields = ["stop_id", "stop_name", "stop_lat", "stop_lon", "district"]

        rows = sorted(
            self.stops.values(),
            key=lambda s: (s.get("district") or "я", s.get("stop_name") or "", s.get("stop_id") or ""),
        )
        # utf-8-sig — чтобы Excel не ломал кириллицу; newline="" — без пустых строк в Windows
        from rq.tables import write_csv
        return write_csv(path, fields, ([stop.get(k) for k in fields] for stop in rows))

    @cached_property
    def transfer_rows(self) -> list[dict[str, str]]:
        """Исходные правила пересадок. Таблица может отсутствовать."""
        return self._read("transfers.txt", required=False)

    @cached_property
    def frequency_rows(self) -> list[dict[str, str]]:
        """Исходные строки, включая exact_times и значения, требующие проверки."""
        return self._read("frequencies.txt", required=False)

    @cached_property
    def frequencies(self) -> dict[str, list[tuple[int | None, int | None, int]]]:
        windows = defaultdict(list)
        for row in self.frequency_rows:
            windows[row["trip_id"]].append(
                (parse_time(row["start_time"]), parse_time(row["end_time"]), int(row["headway_secs"]))
            )
        return windows

    # ---------- чтение файлов ----------
    def _open(self, name: str):
        if self.path.is_dir():
            file = self.path / name
            return open(file, encoding="utf-8-sig", newline="") if file.exists() else None
        archive = zipfile.ZipFile(self.path)
        candidates = [n for n in archive.namelist() if n == name or n.endswith("/" + name)]
        if not candidates:
            return None
        return io.TextIOWrapper(archive.open(candidates[0]), encoding="utf-8-sig", newline="")

    def _read(self, name: str, required: bool = True):
        handle = self._open(name)
        if handle is None:
            if required:
                raise FileNotFoundError(f"В фиде нет файла {name}")
            return []
        with handle:
            return list(csv.DictReader(handle))

    @property
    def stop_times(self) -> dict[str, list["StopTime"]]:
        """trip_id -> список остановок рейса по возрастанию stop_sequence (загружается лениво)."""
        if self._stop_times is None:
            by_trip = defaultdict(list)
            no_pickup, no_drop_off = set(), set()
            handle = self._open("stop_times.txt")
            if handle is None:
                raise FileNotFoundError("В фиде нет файла stop_times.txt")
            with handle:
                reader = csv.reader(handle)
                header = next(reader)
                i_trip, i_stop, i_seq = header.index("trip_id"), header.index("stop_id"), header.index("stop_sequence")
                i_arr, i_dep = header.index("arrival_time"), header.index("departure_time")
                i_pickup = header.index("pickup_type") if "pickup_type" in header else None
                i_drop_off = header.index("drop_off_type") if "drop_off_type" in header else None
                for r in reader:
                    trip_id, seq = r[i_trip], int(r[i_seq])
                    by_trip[trip_id].append(StopTime(
                        r[i_stop], seq, parse_time(r[i_arr]), parse_time(r[i_dep])
                    ))
                    if i_pickup is not None and i_pickup < len(r) and r[i_pickup] not in ("", "0"):
                        no_pickup.add((trip_id, seq))
                    if i_drop_off is not None and i_drop_off < len(r) and r[i_drop_off] not in ("", "0"):
                        no_drop_off.add((trip_id, seq))
            for rows in by_trip.values():
                rows.sort(key=lambda x: x.seq)
            self._no_pickup = frozenset(no_pickup)
            self._no_drop_off = frozenset(no_drop_off)
            self._stop_times = dict(by_trip)
        return self._stop_times

    def stop_restrictions(self) -> tuple[frozenset[tuple[str, int]], frozenset[tuple[str, int]]]:
        """Пары (trip_id, stop_sequence) без обычной посадки и высадки соответственно."""
        _ = self.stop_times
        return self._no_pickup, self._no_drop_off

    # ---------- календарь ----------
    @staticmethod
    def parse_date(text: str) -> dt.date:
        return dt.date.fromisoformat(text)

    def service_active(self, service_id: str, day: dt.date) -> bool:
        key = day.strftime("%Y%m%d")
        exception = self.calendar_dates.get(service_id, {}).get(key)
        if exception == "1":
            return True
        if exception == "2":
            return False
        row = self.calendar.get(service_id)
        if not row:
            return False
        if not (row["start_date"] <= key <= row["end_date"]):
            return False
        weekday = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"][day.weekday()]
        return row[weekday] == "1"

    def active_trips(self, day: dt.date) -> list[str]:
        return [tid for tid, t in self.trips.items() if self.service_active(t["service_id"], day)]

    def date_range(self) -> tuple[str, str] | None:
        dates = [r["start_date"] for r in self.calendar.values()] + [r["end_date"] for r in self.calendar.values()]
        dates += [d for svc in self.calendar_dates.values() for d in svc]
        return (min(dates), max(dates)) if dates else None

    # ---------- рейсы и отправления ----------
    def route_name(self, route_id: str) -> str:
        r = self.routes.get(route_id, {})
        return r.get("route_short_name") or r.get("route_long_name") or route_id

    def _trip_instances(self, trip_id: str):
        """Сдвиги рейса во времени: [0] для обычного рейса, несколько для frequencies.txt."""
        windows = self.frequencies.get(trip_id) if self.expand_frequencies else None
        if not windows:
            return [0]
        first = self.stop_times[trip_id][0]
        base = first.dep if first.dep is not None else first.arr
        shifts = []
        for start, end, headway in windows:
            t = start
            while t < end:
                shifts.append(t - base)
                t += headway
        return shifts

    def departures(self, stop_id: str, day: dt.date, include_last_stop: bool = False) -> list[Departure]:
        """Все отправления с одной остановки за дату обслуживания, по времени."""
        return self.departures_many([stop_id], day, include_last_stop).get(stop_id, [])

    def departures_many(self, stop_ids, day: dt.date, include_last_stop: bool = False) -> dict[str, list[Departure]]:
        """Отправления сразу для набора остановок за один проход. stop_ids=None — для всех остановок."""
        wanted = None if stop_ids is None else set(stop_ids)
        by_stop = defaultdict(list)
        for trip_id in self.active_trips(day):
            rows = self.stop_times.get(trip_id, [])
            for i, row in enumerate(rows):
                if wanted is not None and row.stop_id not in wanted:
                    continue
                if i == len(rows) - 1 and not include_last_stop:
                    continue
                t = row.dep if row.dep is not None else row.arr
                if t is None:
                    continue
                trip = self.trips[trip_id]
                for shift in self._trip_instances(trip_id):
                    by_stop[row.stop_id].append(Departure(
                        time=t + shift, route_id=trip["route_id"],
                        route_name=self.route_name(trip["route_id"]), trip_id=trip_id,
                        direction_id=trip.get("direction_id", ""),
                        headsign=trip.get("trip_headsign", ""), stop_sequence=row.seq,
                    ))
        for deps in by_stop.values():
            deps.sort(key=lambda d: (d.time, d.route_name))
        return dict(by_stop)

    def frequency_headway(self, trip_id: str, time: int) -> int | None:
        """headway_secs из frequencies.txt для рейса в момент time (секунды) или None."""
        for start, end, headway in self.frequencies.get(trip_id, []):
            if start <= time < end:
                return headway
        return None

    def trip_times(self, trip_id: str, shift: int = 0) -> list[tuple[str, int | None, int | None]]:
        """Проход рейса по остановкам: (stop_id, прибытие, отправление) в секундах, со сдвигом shift."""
        return [(r.stop_id,
                 None if r.arr is None else r.arr + shift,
                 None if r.dep is None else r.dep + shift) for r in self.stop_times.get(trip_id, [])]

    def find_stops(self, text: str) -> list[dict]:
        text = text.lower()
        return [s for s in self.stops.values() if text in s.get("stop_name", "").lower()]


def gaps(times: list[int | float]) -> list[float]:
    """Разности между соседними моментами времени (секунды)."""
    times = sorted(times)
    return [b - a for a, b in zip(times, times[1:])]
