from __future__ import annotations

from rq.gtfs_tools import Feed
from rq.qa.problems import Problem, sample_trips


VALID_DIRECTIONS = {"0", "1", "", None}
VALID_ROUTE_TYPES = {
    "0", "1", "2", "3", "4",
    "5", "6", "7", "11", "12",
}

def check_routes(feed: Feed) -> list[Problem]:
    invalid_directions = [
        trip_id
        for trip_id, trip in feed.trips.items()
        if trip.get("direction_id") not in VALID_DIRECTIONS
    ]

    missing_directions = [
        trip_id
        for trip_id, trip in feed.trips.items()
        if trip.get("direction_id") in ("", None)
    ]

    invalid_routes = {
        route_id
        for route_id, route in feed.routes.items()
        if route.get("route_type") not in VALID_ROUTE_TYPES
    }

    affected_trips = {
        trip_id
        for trip_id, trip in feed.trips.items()
        if trip["route_id"] in invalid_routes
    }

    return [
        Problem(
            problem_id="trip_direction_invalid",
            description="Недопустимое значение direction_id",
            unit="trip row",
            records=len(invalid_directions),
            trips=len(invalid_directions),
            routes=len({feed.trips[tid]["route_id"] for tid in invalid_directions}),
            example_trip_ids=sample_trips(invalid_directions),
        ),
        Problem(
            problem_id="trip_direction_missing",
            description="Не задан direction_id (допустимо по GTFS)",
            unit="trip row",
            records=len(missing_directions),
            trips=len(missing_directions),
            routes=len({feed.trips[tid]["route_id"] for tid in missing_directions}),
            example_trip_ids=sample_trips(missing_directions),
        ),
        Problem(
            problem_id="route_type_invalid",
            description="Недопустимое значение route_type по базовой спецификации GTFS",
            unit="route row",
            records=len(invalid_routes),
            trips=len(affected_trips),
            routes=len(invalid_routes),
            example_trip_ids=sample_trips(affected_trips),
        )
    ]
