"""График T(t) для заданной пары из выгрузки дневных профилей."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MultipleLocator

from rq.gtfs_tools import format_time
from rq.journey_study import csv_seconds, read_profiles


def plot_journey_profile(pair_id: str, path: Path) -> Path:
    days = defaultdict(list)
    for row in read_profiles():
        if row["pair_id"] == pair_id:
            days[row["date"]].append(row)
    if not days:
        raise ValueError(f"Нет профиля для пары {pair_id!r}")

    fig = Figure(figsize=(10, 6), layout="constrained")
    axes = fig.subplots(len(days), squeeze=False, sharex=True, sharey=True)
    styles = (
        ("direct_time_s", "Прямой рейс", "#315e9e", "-"),
        ("transfer_time_s", "Одна пересадка", "#a84d1d", "--"),
    )
    visible = set()
    for ax, (date, series) in zip(axes[:, 0], sorted(days.items())):
        series.sort(key=lambda row: int(row["t_depart_s"]))
        times = [int(row["t_depart_s"]) / 3600 for row in series]
        unavailable = []
        for column, label, color, linestyle in styles:
            values = [csv_seconds(row[column]) for row in series]
            if any(value is not None for value in values):
                visible.add(column)
                ax.plot(times, [value / 60 if value is not None else float("nan") for value in values],
                        color=color, linestyle=linestyle, linewidth=1.3)
            else:
                unavailable.append(label.lower())
        day_label = {"weekday": "будний", "weekend": "выходной"}.get(series[0]["day_type"], series[0]["day_type"])
        shown_date = ".".join(reversed(date.split("-")))
        title = f"{shown_date} · {day_label}"
        if unavailable:
            title += f" · нет в выборке ({', '.join(unavailable)})"
        ax.set_title(title, loc="left", fontsize=11)
        ax.set_ylabel("Длительность, мин")
        ax.grid(axis="y", alpha=0.25)
    axes[0, 0].set_ylim(bottom=0)
    handles = [
        Line2D([], [], label=label, color=color, linestyle=linestyle)
        for column, label, color, linestyle in styles if column in visible
    ]
    if handles:
        fig.legend(handles=handles, loc="outside lower center", ncol=len(handles), frameon=False)
    fig.suptitle(next(iter(days.values()))[0]["pair_name"], fontsize=15)
    axes[-1, 0].set_xlabel("Время выхода")
    axes[-1, 0].xaxis.set_major_locator(MultipleLocator(2))
    axes[-1, 0].xaxis.set_major_formatter(FuncFormatter(lambda value, _: format_time(value * 3600)[:5]))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    return path
