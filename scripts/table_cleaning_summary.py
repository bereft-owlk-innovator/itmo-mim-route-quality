"""Сводка очистки по правилам: results/tables/cleaning_summary.csv. Читает журнал data/clean/cleaning_log.csv."""
from rq.clean import LOG_NAME, read_log, summarize
from rq.feed import CLEAN_FEED
from rq.tables import TABLES, write_csv

COLUMNS = ["rule", "description", "action", "records", "trips", "routes"]


def main():
    log = CLEAN_FEED / LOG_NAME
    if not log.exists():
        raise SystemExit("Нет журнала очистки: сначала выполните `uv run python scripts/t1_clean.py`")
    print(write_csv(TABLES / "cleaning_summary.csv", COLUMNS, summarize(read_log(log))))


if __name__ == "__main__":
    main()
