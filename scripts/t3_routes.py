"""Раздел 5. Таблица и график показателей маршрутов на очищенном фиде.

    uv run python scripts/t3_routes.py
    uv run python scripts/t3_routes.py --comparison
"""
import argparse

from rq import load_feed
from rq.objects import load_objects, selected_windows
from rq.route_figures import plot_route_metrics
from rq.route_study import write_route_table
from rq.tables import FIGURES, TABLES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--comparison", action="store_true",
        help="Воспроизвести исходную выборку для сравнения политик (routes).",
    )
    args = parser.parse_args()
    cfg = load_objects()
    feed = load_feed("clean")
    name = "route_metrics" if args.comparison else "t3_routes"
    table = write_route_table(feed, cfg, TABLES / f"{name}.csv", comparison=args.comparison)
    print(table)
    print(plot_route_metrics(table, selected_windows(cfg), FIGURES / f"{name}.png"))


if __name__ == "__main__":
    main()
