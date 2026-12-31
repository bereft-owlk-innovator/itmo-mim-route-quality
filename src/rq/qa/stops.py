from __future__ import annotations

from rq.gtfs_tools import Feed
from rq.qa.problems import Problem, sample_trips


REQUIRED_NAME_TYPES = {"", "0", "1", "2"}
# Приблизительная область Санкт-Петербурга.
# Координаты: latitude, longitude.
SPB_BOUNDS = {
    "lat_min": 59.6,
    "lat_max": 60.2,
    "lon_min": 29.4,
    "lon_max": 30.8,
}

def check_stops(feed: Feed) -> list[Problem]:
    """Проверяет наличие обязательных названий остановок и станций."""

    missing_names = {
        stop_id
        for stop_id, stop in feed.stops.items()
        if stop.get("location_type", "").strip() in REQUIRED_NAME_TYPES
        and not (stop.get("stop_name") or "").strip()
    }

    # Находим рейсы, использующие остановки без названий.
    affected_trips = {
        trip_id
        for trip_id, rows in feed.stop_times.items()
        if any(row.stop_id in missing_names for row in rows)
    }

    # Определяем маршруты, затронутые проблемой.
    affected_routes = {
        feed.trips[trip_id]["route_id"]
        for trip_id in affected_trips
        if trip_id in feed.trips
    }

    return [
        Problem(
            problem_id="stop_name_missing",
            description="Отсутствует обязательное название остановки или станции",
            unit="stop row",
            records=len(missing_names),
            trips=len(affected_trips),
            routes=len(affected_routes),
            example_trip_ids=sample_trips(affected_trips),
        )
    ]



def check_stop_coordinates(feed: Feed) -> list[Problem]:
    invalid = set()
    outside_spb = set()

    for stop_id, stop in feed.stops.items():
        try:
            lat = float(stop["stop_lat"])
            lon = float(stop["stop_lon"])
        except (ValueError, TypeError, KeyError):
            invalid.add(stop_id)
            continue

        # Проверка допустимого диапазона координат.
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            invalid.add(stop_id)
            continue

        # Проверка приблизительной географической области.
        if not (
            SPB_BOUNDS["lat_min"] <= lat <= SPB_BOUNDS["lat_max"]
            and SPB_BOUNDS["lon_min"] <= lon <= SPB_BOUNDS["lon_max"]
        ):
            outside_spb.add(stop_id)

    def affected(stop_ids: set[str]) -> tuple[set[str], set[str]]:
        trips = {
            trip_id
            for trip_id, rows in feed.stop_times.items()
            if any(row.stop_id in stop_ids for row in rows)
        }

        routes = {
            feed.trips[trip_id]["route_id"]
            for trip_id in trips
            if trip_id in feed.trips
        }

        return trips, routes

    results = []

    for problem_id, description, stop_ids in [
        (
            "stop_coordinates_invalid",
            "Некорректные или отсутствующие координаты остановок",
            invalid,
        ),
        (
            "stop_coordinates_outside_spb",
            "Координаты остановок за пределами исследуемой области СПб",
            outside_spb,
        ),
    ]:
        trips, routes = affected(stop_ids)

        results.append(
            Problem(
                problem_id=problem_id,
                description=description,
                unit="stop row",
                records=len(stop_ids),
                trips=len(trips),
                routes=len(routes),
                example_trip_ids=sample_trips(trips),
            )
        )

    return results
