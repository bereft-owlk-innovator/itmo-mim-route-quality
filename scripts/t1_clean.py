"""Строит очищенный фид data/clean/ из неизменённого архива и журнал data/clean/cleaning_log.csv.

    uv run python scripts/t1_clean.py
"""
from rq.clean import clean_feed
from rq.feed import CLEAN_FEED, RAW_FEED


def main():
    fixes = clean_feed(RAW_FEED, CLEAN_FEED)
    print(f"{CLEAN_FEED}: исправлений в журнале {len(fixes)}")


if __name__ == "__main__":
    main()
