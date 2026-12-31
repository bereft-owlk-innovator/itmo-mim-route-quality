"""Профили T(t) между Парнасом и Гражданским проспектом."""
from rq.journey_figures import plot_journey_profile
from rq.tables import FIGURES


def main():
    print(plot_journey_profile("parnas_grazhdanskiy", FIGURES / "journey_parnas_grazhdanskiy.png"))


if __name__ == "__main__":
    main()
