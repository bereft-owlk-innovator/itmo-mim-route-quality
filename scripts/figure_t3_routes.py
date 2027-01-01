import csv

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from rq.tables import FIGURES, TABLES


def read_rows():
    with (TABLES / "t3_routes.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def identity(row):
    return row["route_id"], row["direction_id"], row["stop_id"]


def main():
    rows = read_rows()
    days = sorted({(r["day_type"], r["service_date"]) for r in rows})
    windows = sorted({(int(r["start_s"]), r["window"]) for r in rows})
    labels = {}
    for r in rows:
        labels[identity(r)] = f'{r["route_name"]} / {r["direction_id"]} / {r["stop_id"]}'
    keys = sorted(labels, key=lambda key: (labels[key], key))

    fig, axes = plt.subplots(
        len(days), len(windows), squeeze=False, sharex=True,
        figsize=(12, max(5, len(days) * (1.8 + 0.36 * len(keys)))),
        layout="constrained",
    )
    for i, (kind, day) in enumerate(days):
        for j, (_, window) in enumerate(windows):
            ax = axes[i][j]
            panel = {
                identity(r): r for r in rows
                if r["day_type"] == kind and r["service_date"] == day and r["window"] == window
            }
            ax.set_yticks(range(len(keys)), [labels[key] for key in keys])
            ax.invert_yaxis()
            for y, key in enumerate(keys):
                r = panel[key]
                n = int(r["departures"])
                wait = float(r["truncated_wait_s"]) / 60
                ax.barh(y, wait, color="#3378a5" if n else "#c4c4c4")
                ax.annotate(f"N={n}", (wait, y), xytext=(4, 0),
                            textcoords="offset points", va="center", fontsize=8)
            sample = next(iter(panel.values()))
            ax.set_title(f'{day} · {sample["start_hms"][:5]}–{sample["end_hms"][:5]}')
            ax.set_xlabel("Ожидание до отправления или конца окна, мин")
            ax.margins(x=0.18)

    fig.suptitle("Маршрут / направление / stop_id · серый цвет: отправлений нет")
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / "t3_routes.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    main()
