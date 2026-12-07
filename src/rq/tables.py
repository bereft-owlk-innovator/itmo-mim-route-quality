"""Запись таблиц результатов в единый формат CSV (см. CONTRIBUTING.md)."""
from __future__ import annotations

import csv
from collections.abc import Iterable, Sequence
from pathlib import Path

from rq.feed import ROOT

RESULTS = ROOT / "results"
TABLES = RESULTS / "tables"
FIGURES = RESULTS / "figures"


def write_csv(path: str | Path, columns: Sequence[str], rows: Iterable[Sequence]) -> Path:
    """UTF-8 без BOM, разделитель «,», первая строка — заголовок, конец строки «\\n».

    None записывается пустой ячейкой, число с плавающей точкой — с точкой и без округления.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(columns)
        for row in rows:
            if len(row) != len(columns):
                raise ValueError(f"Строка {row!r} не соответствует колонкам {list(columns)}")
            w.writerow("" if v is None else v for v in row)
    return path
