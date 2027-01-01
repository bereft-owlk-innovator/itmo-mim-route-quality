"""Сопоставление показателей N, G и W без усреднения по направлениям."""
from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path

from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

from rq.gtfs_tools import format_time

INK = "#172d42"
MUTED = "#465d72"
DAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
PANELS = (
    ("departures", "Число отправлений", "#eff5ff", "#184981"),
    ("max_gap_s", "Макс. интервал, мин", "#fff4e9", "#9b3c0d"),
    ("truncated_wait_s", "Среднее ожидание, мин", "#e6f7f4", "#006157"),
)


def plot_route_metrics(table: Path, windows, path: Path) -> Path:
    with table.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    dates = sorted({dt.date.fromisoformat(r["date"]) for r in rows}, key=lambda d: d.weekday())
    routes = {r["route_id"]: r["route_name"] for r in rows}

    def route_order(key):
        name = routes[key[0]]
        prefix = re.match(r"\d+", name)
        return (int(prefix[0]) if prefix else float("inf"), name, *key)

    directions = sorted(
        {(r["route_id"], r["direction_id"]) for r in rows},
        key=route_order,
    )
    cells = {(r["route_id"], r["direction_id"], r["window"], r["date"]): r for r in rows}
    columns = [(w, date) for w in windows for date in dates]
    matrix = [[cells[rid, direction, w, day.isoformat()] for w, day in columns]
              for rid, direction in directions]

    height = 3.0 + 0.41 * len(directions)
    fig = Figure(figsize=(13, height), facecolor="white")
    axes = fig.subplots(1, 3)
    fig.subplots_adjust(left=0.145, right=0.982, bottom=0.87 / height, top=1 - 2.13 / height, wspace=0.095)
    fig.text(0.026, 1 - 0.41 / height, "Отправления и ожидание по расписанию",
             fontsize=21, weight="bold", color=INK)
    calendar = "   ·   ".join(f"{DAYS[d.weekday()]} {d:%d.%m.%Y}" for d in dates)
    fig.text(0.027, 1 - 0.76 / height, f"Санкт-Петербург    /    {calendar}", fontsize=12, color=MUTED)

    for ax, (field, title, light, dark) in zip(axes, PANELS):
        values = [[float(r[field]) for r in row] for row in matrix]
        cmap = LinearSegmentedColormap.from_list(field, (light, dark))
        image = ax.imshow(values, cmap=cmap, aspect="auto", vmin=0, interpolation="nearest")
        ax.set_axis_off()
        ax.set_title(title, pad=54, fontsize=13, weight="bold", color=dark)
        for i, (start, end) in enumerate(windows.values()):
            label = "–".join(format_time(s).removesuffix(":00") for s in (start, end))
            x = (i + 0.5) * len(dates) - 0.5
            ax.text(x, -1.61, label, ha="center", va="center", color=INK, fontsize=11, weight="bold")
        for j, (_, date) in enumerate(columns):
            ax.text(j, -0.91, DAYS[date.weekday()], ha="center", va="center", fontsize=11, color=MUTED)
            if j:
                ax.axvline(j - 0.5, lw=4 if j % len(dates) == 0 else 1, color="white")
        for i, row in enumerate(values):
            if i:
                new_route = directions[i][0] != directions[i - 1][0]
                ax.axhline(i - 0.5, lw=4 if new_route else 1, color="white")
            for j, value in enumerate(row):
                if field == "departures":
                    label = str(int(value))
                elif field == "max_gap_s":
                    label = f"{value / 60:g}"
                else:
                    label = f"{value / 60:.1f}"
                ax.text(j, i, label.replace(".", ","), ha="center", va="center", fontsize=12,
                        color="white" if image.norm(value) > 0.70 else INK)

    left = axes[0].get_yaxis_transform()
    for x, label in [(-0.366, "Маршрут"), (-0.133, "Напр.")]:
        axes[0].text(x, -0.91, label, transform=left, ha="center", va="center", fontsize=10, color=MUTED)
    for i, (rid, direction) in enumerate(directions):
        axes[0].text(-0.366, i, routes[rid], transform=left, ha="center", va="center",
                     fontsize=12, weight="bold", color=INK)
        axes[0].text(-0.133, i, direction, transform=left, ha="center", va="center", fontsize=11, color=MUTED)

    fig.text(0.027, 0.47 / height,
             "Интервалы включают края окна. Ожидание ограничено следующим отправлением или концом окна.",
             color=INK, fontsize=11)
    fig.text(0.027, 0.18 / height,
             "Чем темнее ячейка, тем больше значение. У каждого показателя своя шкала.",
             color=MUTED, fontsize=10)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200, metadata={"Software": None})
    return path
