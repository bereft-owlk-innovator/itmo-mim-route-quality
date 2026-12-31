"""Визуализация показателей качества остановок."""

import csv

import matplotlib.pyplot as plt

from rq.tables import FIGURES, TABLES


def main():
    path = TABLES / "stop_metrics.csv"

    with path.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    labels = [
        row["stop_id"]
        for row in rows
    ]

    waiting = [
        float(row["expected_wait_seconds"]) / 60
        if row["expected_wait_seconds"]
        else float("nan")
        for row in rows
    ]

    accessibility = [
        float(row["reachability"]) * 100
        if row["reachability"]
        else float("nan")
        for row in rows
    ]

    fig, axes = plt.subplots(
        2,
        1,
        figsize=(12, 8),
        sharex=True,
        layout="constrained",
    )

    axes[0].bar(
        labels,
        waiting,
        color="steelblue",
    )

    axes[0].set_title(
        "Математическое ожидание времени ожидания"
    )

    axes[0].set_ylabel("Время, мин")

    axes[1].bar(
        labels,
        accessibility,
        color="seagreen",
    )

    limit_min = int(rows[0]["reachability_limit_s"]) / 60

    axes[1].set_title(
        f"Топологическая достижимость за {limit_min:g} мин"
    )

    axes[1].set_ylabel("Доля остановок, %")
    axes[1].set_xlabel("Идентификатор остановки")

    for ax in axes:
        ax.grid(axis="y", alpha=0.3)
        ax.set_axisbelow(True)

    FIGURES.mkdir(
        parents=True,
        exist_ok=True,
    )

    output = FIGURES / "stop_metrics.png"

    fig.savefig(output, dpi=200)

    plt.close(fig)

    print(output)


if __name__ == "__main__":
    main()
