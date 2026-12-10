"""Воспроизводимая очистка фида: исходный архив читается, исправленные таблицы пишутся в data/clean/.

Решения принимаются по результатам QA (report/sections/03_task1.md). Каждое исправление
попадает в журнал `Fix`; из журнала можно восстановить, что именно изменилось и почему.

Правила:

- calendar_open_end_date — `end_date` раньше `start_date` (заглушка выгрузки): сервис действует
  с `start_date` без конца, `end_date` заменяется на OPEN_END_DATE;
- trip_without_stop_times — рейс без строк в stop_times.txt не даёт ни одного отправления: рейс удаляется;
- trip_duplicate — рейс с тем же маршрутом, сервисом, направлением и теми же остановками и
  временами, что у более раннего рейса из trips.txt: удаляется повтор;
- stop_times_orphan — строки stop_times.txt неизвестного рейса: строки удаляются;
- frequencies_orphan — строка frequencies.txt относится к удалённому или неизвестному рейсу: строка удаляется.

Остальное (frequencies.txt оставшихся рейсов, время после 24:00) не меняется.
"""
from __future__ import annotations

import csv
import hashlib
import io
import shutil
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from rq.tables import write_csv

OPEN_END_DATE = "20991231"
TABLES = ("stops.txt", "routes.txt", "trips.txt", "calendar.txt", "calendar_dates.txt",
          "stop_times.txt", "frequencies.txt")
LOG_NAME = "cleaning_log.csv"
LOG_COLUMNS = ("rule", "action", "table", "key", "trip_id", "route_id", "detail")

RULES = {
    "calendar_open_end_date": "end_date раньше start_date: end_date заменён на открытый",
    "trip_without_stop_times": "Рейс без строк в stop_times.txt",
    "trip_duplicate": "Рейс повторяет остановки и времена более раннего рейса того же маршрута, сервиса и направления",
    "stop_times_orphan": "Строки stop_times.txt с trip_id, которого нет в trips.txt",
    "frequencies_orphan": "Строка frequencies.txt относится к удалённому или неизвестному рейсу",
}


@dataclass(frozen=True)
class Fix:
    rule: str
    action: str     # "fix" — значение изменено, "drop" — запись удалена
    table: str
    key: str        # service_id для календаря, trip_id для рейсов и frequencies.txt
    detail: str
    trip_id: str = ""
    route_id: str = ""


def _open(path: Path, name: str):
    if path.is_dir():
        file = path / name
        return open(file, encoding="utf-8-sig", newline="") if file.exists() else None
    archive = zipfile.ZipFile(path)
    found = [n for n in archive.namelist() if n == name or n.endswith("/" + name)]
    if not found:
        return None
    return io.TextIOWrapper(archive.open(found[0]), encoding="utf-8-sig", newline="")


def _read(path: Path, name: str, required: bool = True) -> tuple[list[str], Iterator[list[str]]] | None:
    handle = _open(path, name)
    if handle is None:
        if required:
            raise FileNotFoundError(f"В фиде нет файла {name}")
        return None
    reader = csv.reader(handle)

    def rows():
        with handle:
            yield from reader

    header = next(reader)
    return header, rows()


def _write(path: Path, header: list[str], rows: Iterable[list[str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def _stop_time_digests(src: Path) -> tuple[dict[str, int], dict[str, str]]:
    """trip_id -> число строк stop_times.txt и отпечаток остановок и времён по возрастанию stop_sequence."""
    header, rows = _read(src, "stop_times.txt")
    i_trip, i_seq, i_stop = header.index("trip_id"), header.index("stop_sequence"), header.index("stop_id")
    i_arr, i_dep = header.index("arrival_time"), header.index("departure_time")
    by_trip = defaultdict(list)
    for r in rows:
        by_trip[r[i_trip]].append((int(r[i_seq]), r[i_stop], r[i_arr], r[i_dep]))
    counts, digests = {}, {}
    for trip_id, items in by_trip.items():
        items.sort()
        counts[trip_id] = len(items)
        digests[trip_id] = hashlib.sha1("\n".join(f"{s},{a},{d}" for _, s, a, d in items).encode()).hexdigest()
    return counts, digests


def clean_feed(src: str | Path, dst: str | Path) -> list[Fix]:
    """Строит очищенный фид в папке dst из архива или папки src и возвращает журнал исправлений.

    Источник не изменяется. Результат собирается во временной папке и заменяет dst целиком,
    поэтому прерванный запуск не оставляет частично записанный фид.
    """
    src, dst = Path(src), Path(dst)
    tmp = dst.with_name(dst.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    fixes: list[Fix] = []

    stop_time_counts, digests = _stop_time_digests(src)

    header, rows = _read(src, "trips.txt")
    i_id, i_route = header.index("trip_id"), header.index("route_id")
    i_service, i_dir = header.index("service_id"), header.index("direction_id")
    all_trips, kept, kept_rows, first_by_signature = set(), set(), [], {}
    dropped_trips: dict[str, tuple[str, str]] = {}  # trip_id -> (правило, route_id)
    for r in rows:
        trip_id, route_id = r[i_id], r[i_route]
        all_trips.add(trip_id)
        if trip_id not in stop_time_counts:
            fixes.append(Fix("trip_without_stop_times", "drop", "trips.txt", trip_id, "нет строк в stop_times.txt",
                             trip_id, route_id))
            dropped_trips[trip_id] = ("trip_without_stop_times", route_id)
            continue
        signature = (route_id, r[i_service], r[i_dir], digests[trip_id])
        original = first_by_signature.setdefault(signature, trip_id)
        if original != trip_id:
            fixes.append(Fix("trip_duplicate", "drop", "trips.txt", trip_id,
                             f"повтор рейса {original}; удалено строк stop_times.txt: {stop_time_counts[trip_id]}",
                             trip_id, route_id))
            dropped_trips[trip_id] = ("trip_duplicate", route_id)
            continue
        kept.add(trip_id)
        kept_rows.append(r)
    _write(tmp / "trips.txt", header, kept_rows)
    for trip_id in sorted(stop_time_counts.keys() - all_trips):
        fixes.append(Fix("stop_times_orphan", "drop", "stop_times.txt", trip_id,
                         f"удалено строк: {stop_time_counts[trip_id]}"))

    header, rows = _read(src, "stop_times.txt")
    i_trip = header.index("trip_id")
    _write(tmp / "stop_times.txt", header, (r for r in rows if r[i_trip] in kept))

    header, rows = _read(src, "calendar.txt", required=False) or (None, None)
    if header is not None:
        i_service, i_start, i_end = header.index("service_id"), header.index("start_date"), header.index("end_date")
        calendar_rows = []
        for r in rows:
            if r[i_start] > r[i_end]:
                fixes.append(Fix("calendar_open_end_date", "fix", "calendar.txt", r[i_service],
                                 f"end_date {r[i_end]} -> {OPEN_END_DATE}"))
                r = r[:i_end] + [OPEN_END_DATE] + r[i_end + 1:]
            calendar_rows.append(r)
        _write(tmp / "calendar.txt", header, calendar_rows)

    header, rows = _read(src, "frequencies.txt", required=False) or (None, None)
    if header is not None:
        i_trip = header.index("trip_id")
        frequency_rows = []
        for r in rows:
            if r[i_trip] in kept:
                frequency_rows.append(r)
                continue
            reason, route_id = dropped_trips.get(r[i_trip], ("trip_unknown", ""))
            fixes.append(Fix("frequencies_orphan", "drop", "frequencies.txt", r[i_trip], f"рейс удалён: {reason}",
                             r[i_trip] if route_id else "", route_id))
        _write(tmp / "frequencies.txt", header, frequency_rows)

    for name in ("stops.txt", "routes.txt", "calendar_dates.txt"):
        table = _read(src, name, required=name != "calendar_dates.txt")
        if table is not None:
            _write(tmp / name, *table)

    write_log(fixes, tmp / LOG_NAME)
    if dst.exists():
        shutil.rmtree(dst)
    tmp.rename(dst)
    return fixes


def write_log(fixes: Iterable[Fix], path: str | Path) -> Path:
    rows = sorted(fixes, key=lambda f: (f.rule, f.table, f.key, f.detail))
    return write_csv(path, LOG_COLUMNS, [[f.rule, f.action, f.table, f.key, f.trip_id, f.route_id, f.detail] for f in rows])


def read_log(path: str | Path) -> list[Fix]:
    with Path(path).open(encoding="utf-8", newline="") as f:
        return [Fix(r["rule"], r["action"], r["table"], r["key"], r["detail"], r["trip_id"], r["route_id"])
                for r in csv.DictReader(f)]


def summarize(fixes: Iterable[Fix]) -> list[list]:
    """Строки сводки по правилам: правило, действие, число записей, затронутые рейсы и маршруты."""
    grouped = defaultdict(list)
    for fix in fixes:
        grouped[fix.rule, fix.action].append(fix)
    return [
        [rule, RULES[rule], action, len(items),
         len({f.trip_id for f in items if f.trip_id}) or None, len({f.route_id for f in items if f.route_id}) or None]
        for (rule, action), items in sorted(grouped.items())
    ]
