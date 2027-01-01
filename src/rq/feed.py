"""Загрузка зафиксированной версии фида по заданной политике."""
from __future__ import annotations

from pathlib import Path

from rq.gtfs_tools import Feed
from rq.policy import DEFAULT_POLICY, Policy

ROOT = Path(__file__).resolve().parents[2]
RAW_FEED = ROOT / "data" / "2026-12-07" / "ru-spb-feed.zip"
CLEAN_FEED = ROOT / "data" / "clean"
SOURCES = {"raw": RAW_FEED, "clean": CLEAN_FEED}


def load_feed(policy: Policy | str | Path, path: str | Path | None = None) -> Feed:
    """Читает GTFS (zip или папку) и применяет политику. Исходный архив не меняется.

    load_feed("clean") эквивалентен load_feed(DEFAULT_POLICY, "clean").
    При явной политике источник по умолчанию тоже "clean".
    "clean" — очищенный фид data/clean/ (строится `scripts/t1_clean.py`), "raw" — исходный архив
    без исправлений; любое другое значение — путь к архиву или папке.
    """
    if isinstance(policy, (str, Path)):
        if path is not None:
            raise TypeError("Источник фида указан дважды")
        path, policy = policy, DEFAULT_POLICY
    elif path is None:
        path = "clean"
    if isinstance(path, str) and path in SOURCES:
        path = SOURCES[path]
        if not path.exists():
            raise FileNotFoundError(f"Нет {path}: сначала выполните `uv run python scripts/t1_clean.py`")
    return Feed(path, expand_frequencies=policy.frequencies != "keep_trips")
