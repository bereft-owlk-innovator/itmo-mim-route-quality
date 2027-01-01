"""Общий формат строки выгрузки qa_problems.csv: одна проверка — одна строка."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from heapq import nsmallest
from pathlib import Path

from rq.tables import TABLES, write_csv

QA_PROBLEMS_CSV = TABLES / "qa_problems.csv"
COLUMNS = ("problem_id", "description", "unit", "records", "trips", "routes", "example_trip_ids")


@dataclass(frozen=True)
class Problem:
    problem_id: str
    description: str
    unit: str      # что считает колонка records: строка файла, service_id, ...
    records: int   # затронутые записи
    trips: int     # затронутые рейсы из trips.txt
    routes: int    # затронутые маршруты
    example_trip_ids: tuple[str, ...] = ()


def sample_trips(trip_ids: Iterable[str]) -> tuple[str, ...]:
    """До двух воспроизводимых примеров из уникальных trip_id проверки."""
    return tuple(nsmallest(2, trip_ids))


def write_problems(problems: Iterable[Problem], path: str | Path = QA_PROBLEMS_CSV) -> Path:
    rows = sorted(problems, key=lambda p: p.problem_id)
    return write_csv(path, COLUMNS, [
        [p.problem_id, p.description, p.unit, p.records, p.trips, p.routes, ";".join(p.example_trip_ids)]
        for p in rows
    ])
