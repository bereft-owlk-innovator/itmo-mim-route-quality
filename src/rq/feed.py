"""Загрузка зафиксированной версии фида по заданной политике."""
from __future__ import annotations

from pathlib import Path

from rq.gtfs_tools import Feed
from rq.policy import Policy

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FEED = ROOT / "data" / "2026-12-07" / "ru-spb-feed.zip"


def load_feed(policy: Policy, path: str | Path = DEFAULT_FEED) -> Feed:
    """Читает GTFS (zip или папку) и применяет политику. Исходный архив не меняется."""
    return Feed(path, expand_frequencies=policy.frequencies != "keep_trips")
