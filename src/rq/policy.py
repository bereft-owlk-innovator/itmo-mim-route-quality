"""Политика обработки времени: как расписание фида превращается в рейсы."""
from __future__ import annotations

from dataclasses import dataclass

# "keep_trips" — каждый рейс из trips.txt учитывается один раз по своему stop_times.txt,
# записи frequencies.txt не размножают рейсы.
# "expand_frequencies" — буквальное чтение спецификации: рейс с записью в frequencies.txt
# заменяется отправлениями с шагом headway_secs внутри окна [start_time, end_time).
FREQUENCIES_MODES = ("keep_trips", "expand_frequencies")


@dataclass(frozen=True)
class Policy:
    frequencies: str = "keep_trips"

    def __post_init__(self):
        if self.frequencies not in FREQUENCIES_MODES:
            raise ValueError(
                f"Неизвестный режим frequencies: {self.frequencies!r}, допустимо: {FREQUENCIES_MODES}"
            )


DEFAULT_POLICY = Policy()
