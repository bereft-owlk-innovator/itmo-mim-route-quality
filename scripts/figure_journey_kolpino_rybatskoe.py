"""Профили T(t) для поездки из Колпина в Невский район."""
from rq.journey_figures import plot_journey_profile
from rq.tables import FIGURES


def main():
    print(plot_journey_profile("kolpino_rybatskoe", FIGURES / "journey_kolpino_rybatskoe.png"))


if __name__ == "__main__":
    main()
