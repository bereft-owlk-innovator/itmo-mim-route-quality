"""Проверка выбора пар по графу направлений Т-16 до расчёта расписаний."""
from rq.journey_study import graph_rows, load_study_feed, read_study
from rq.tables import TABLES, write_csv


def main():
    feed, _, _ = load_study_feed()
    print(write_csv(
        TABLES / "journey_graph.csv",
        ("pair_id", "day_type", "date", "origin_district", "dest_district",
         "common_directions", "transfer_candidates"),
        graph_rows(feed, read_study()),
    ))


if __name__ == "__main__":
    main()
