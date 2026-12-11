"""Сравнение политик keep_trips и expand_frequencies: results/tables/policy_comparison.csv."""
from rq import Policy, load_feed
from rq.policy import FREQUENCIES_MODES
from rq.policy_compare import compare_policies, load_objects, table_columns, table_rows
from rq.tables import TABLES, write_csv


def main():
    feeds = {name: load_feed(Policy(name)) for name in FREQUENCIES_MODES}
    rows = compare_policies(feeds, load_objects())
    print(write_csv(TABLES / "policy_comparison.csv", table_columns(), table_rows(rows)))


if __name__ == "__main__":
    main()
