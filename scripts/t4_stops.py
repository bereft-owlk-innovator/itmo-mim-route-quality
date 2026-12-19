"""Расчёт показателей качества обслуживания остановок.

Запуск из корня проекта:
    uv run python scripts/t4_stops.py

Результаты:
    results/tables/stop_metrics.csv
    results/tables/stop_metric_examples.csv
    results/figures/stop_metrics.png
"""

import json

from rq.feed import ROOT

if __package__:
    from . import (
        figure_stop_metrics,
        table_stop_metrics,
        table_stop_metrics_examples,
    )
else:
    import figure_stop_metrics
    import table_stop_metrics
    import table_stop_metrics_examples


def main() -> None:
    config_path = ROOT / "config/stop_metrics.json"

    config = json.loads(
        config_path.read_text(encoding="utf-8")
    )

    origins = {
        origin
        for origin, _ in config["pairs"]
    }

    if len(origins) < 8:
        raise ValueError(
            "Необходимо как минимум восемь различных "
            "остановок отправления"
        )

    # Проверка показателей на искусственных расписаниях.
    table_stop_metrics_examples.main()

    # Расчёт показателей на очищенном GTFS.
    table_stop_metrics.main()

    # Визуализация результатов.
    figure_stop_metrics.main()


if __name__ == "__main__":
    main()
