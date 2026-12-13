from collections import defaultdict
from itertools import combinations

from figure_t3_routes import identity, main as figure, read_rows
from table_t3_routes import main as table


def label(r):
    return (f'№ {r["route_name"]}, направление {r["direction_id"]}, '
            f'остановка «{r["stop_name"]}» ({r["stop_id"]}), '
            f'{r["service_date"]} {r["start_hms"][:5]}–{r["end_hms"][:5]}')


def wait(r):
    return float(r["truncated_wait_s"]) / 60


def observations(rows):
    served = [r for r in rows if int(r["departures"]) > 0]
    print("### Наблюдения")
    print(f"- Окна без отправлений: {len(rows) - len(served)} из {len(rows)} "
          "комбинаций «направление × окно × дата». На них W не означает время до посадки.")

    if served:
        worst = max(served, key=lambda r: float(r["max_gap_s"]))
        print(f'- Среди окон с отправлениями наибольший провал — '
              f'{float(worst["max_gap_s"]) / 60:.2f} мин: {label(worst)}.')

    comparisons = [
        (a, b) for a, b in combinations(served, 2)
        if (a["service_date"], a["window"], a["departures"])
        == (b["service_date"], b["window"], b["departures"])
    ]
    if comparisons:
        a, b = max(comparisons, key=lambda pair: abs(wait(pair[0]) - wait(pair[1])))
        print(f'- При одинаковом N={a["departures"]} наибольшая разница W — '
              f'{abs(wait(a) - wait(b)):.2f} мин: {label(a)} — {wait(a):.2f} мин; '
              f'{label(b)} — {wait(b):.2f} мин.')
    else:
        print("- В одной дате и одном окне не оказалось двух направлений с одинаковым "
              "положительным числом отправлений; сравнение при фиксированном N не делали.")

    paired = defaultdict(dict)
    for r in served:
        paired[identity(r), r["window"]][r["day_type"]] = r
    both = [(v["weekday"], v["weekend"]) for v in paired.values()
            if {"weekday", "weekend"} <= v.keys()]
    if both:
        a, b = max(both, key=lambda pair: abs(wait(pair[0]) - wait(pair[1])))
        print(f"- В сопоставимых непустых окнах наибольший сдвиг W с буднего "
              f"на выходной — {wait(b) - wait(a):+.2f} мин: {label(a)}; "
              f'в выходной {b["service_date"]} — {wait(b):.2f} мин.')
    else:
        print("- Нет одинакового направления и окна с отправлениями в обе даты; "
              "междневное сравнение W не сделано.")


def main():
    table()
    figure()
    observations(read_rows())


if __name__ == "__main__":
    main()
