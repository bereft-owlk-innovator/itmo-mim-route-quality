"""Действующие рейсы по дням ±14 от даты фида: results/figures/active_trips_by_day.png."""
import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

from rq.qa.calendar import FEED_DATE
from rq.tables import FIGURES, TABLES

LABELS = {
    "trips_spec": "По спецификации",
    "trips_ignore_end_date": "Без учёта end_date",
}
SELECTED_LABELS = {"weekday": "будний день", "weekend": "выходной день"}


def main():
    data = pd.read_csv(TABLES / "active_trips_by_day.csv", parse_dates=["date"])
    long = data.melt(id_vars=["date"], value_vars=list(LABELS), var_name="mode", value_name="trips")
    long["mode"] = long["mode"].map(LABELS)

    sns.set_theme(context="paper", style="whitegrid", font_scale=1.25, palette="colorblind")
    fig, ax = plt.subplots(figsize=(10, 5.2))

    for day in data.loc[data["weekday"] >= 6, "date"]:
        ax.axvspan(day - pd.Timedelta(hours=12), day + pd.Timedelta(hours=12), color="0.5", alpha=0.12, lw=0)

    sns.lineplot(data=long, x="date", y="trips", hue="mode", style="mode", markers=True,
                 dashes=False, linewidth=2.2, markersize=7, ax=ax)

    ax.axvline(pd.Timestamp(FEED_DATE), color="0.35", ls=":", lw=1.3)
    ax.annotate("дата фида", (pd.Timestamp(FEED_DATE), 0), xytext=(4, 8), textcoords="offset points",
                color="0.3", rotation=90, va="bottom", ha="left")

    top = data["trips_ignore_end_date"].max()
    for _, row in data[data["selected"].notna()].iterrows():
        ax.scatter(row["date"], row["trips_ignore_end_date"], s=170, facecolors="none",
                   edgecolors="black", linewidths=1.6, zorder=5)
        ax.annotate(f"{SELECTED_LABELS[row['selected']]}\n{row['date']:%d.%m.%Y}: {row['trips_ignore_end_date']:,}".replace(",", "\u00a0"),
                    (row["date"], row["trips_ignore_end_date"]), xytext=(0, -95), textcoords="offset points",
                    ha="center", fontsize=10, bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="0.6"),
                    arrowprops=dict(arrowstyle="-", color="0.4"))

    ax.set_ylim(-0.03 * top, top * 1.08)
    ax.yaxis.set_major_formatter(lambda v, _: f"{int(v):,}".replace(",", "\u00a0"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
    ax.set_xlabel("Дата обслуживания (серым — суббота и воскресенье)")
    ax.set_ylabel("Действующих рейсов")
    ax.set_title("Рейсы, действующие по календарю фида, ±14 дней от 07.12.2026", loc="left", pad=12)
    ax.legend(title=None, loc="center left", bbox_to_anchor=(0.01, 0.35), frameon=True)
    sns.despine(ax=ax)
    fig.autofmt_xdate(rotation=45, ha="right")
    fig.tight_layout()

    FIGURES.mkdir(parents=True, exist_ok=True)
    out = FIGURES / "active_trips_by_day.png"
    fig.savefig(out, dpi=300, metadata={"Software": None})
    print(out)


if __name__ == "__main__":
    main()
