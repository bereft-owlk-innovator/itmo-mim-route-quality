"""Сверка предварительного конфига с T07 и T16 на зафиксированном фиде."""
from rq import DEFAULT_POLICY, load_feed
from rq.objects import check_t07, check_t16, load_objects, selected_routes, selected_windows
from rq.tables import TABLES, write_csv

COLUMNS = (
    "pair_id", "day_type", "date", "origin", "origin_stop_ids", "origin_district",
    "destination", "destination_stop_ids", "destination_district", "outside", "min_transfers",
)


def main():
    cfg = load_objects()
    clean = load_feed(DEFAULT_POLICY)
    selected_routes(clean, cfg)
    selected_windows(cfg)
    check_t07(load_feed(DEFAULT_POLICY, "raw"), clean, cfg)
    rows = check_t16(clean, cfg)
    print(write_csv(TABLES / "object_pairs.csv", COLUMNS, rows))


if __name__ == "__main__":
    main()
