"""Общий формат строки выгрузки qa_problems.csv: одна проверка — одна строка."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from rq.tables import TABLES, write_csv
from rq import DEFAULT_POLICY, load_feed
from rq.qa.stop_times import check_stop_times, stop_times_report

QA_PROBLEMS_CSV = TABLES / "qa_problems.csv"
COLUMNS = ("problem_id", "description", "unit", "records", "trips", "routes")


@dataclass(frozen=True)
class Problem:
    problem_id: str
    description: str
    unit: str      # что считает колонка records: строка файла, service_id, ...
    records: int   # затронутые записи
    trips: int     # затронутые рейсы из trips.txt
    routes: int    # затронутые маршруты


def write_problems(problems: Iterable[Problem], path: str | Path = QA_PROBLEMS_CSV) -> Path:
    examples = {}
    raw_feed = load_feed(DEFAULT_POLICY, "raw")
    rows = sorted(problems, key=lambda p: p.problem_id)

    stop_problems = check_stop_times(raw_feed, examples=examples)
    problems.extend(stop_problems)  # оставляет в выгрузке прежние проверки T07 и frequencies
    print(stop_times_report(stop_problems, examples))
    return write_csv(path, COLUMNS, [[p.problem_id, p.description, p.unit, p.records, p.trips, p.routes] for p in rows])
