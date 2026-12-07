"""Политика обработки времени: как расписание фида превращается в рейсы."""
from __future__ import annotations

from dataclasses import dataclass

# "keep_trips" — каждый рейс из trips.txt учитывается один раз по своему stop_times.txt,
# записи frequencies.txt не размножают рейсы.
FREQUENCIES_MODES = ("keep_trips",)


@dataclass(frozen=True)
class Policy:
    frequencies: str = "keep_trips"

    def __post_init__(self):
        if self.frequencies not in FREQUENCIES_MODES:
            raise ValueError(
                f"Неизвестный режим frequencies: {self.frequencies!r}, допустимо: {FREQUENCIES_MODES}"
            )


DEFAULT_POLICY = Policy()
