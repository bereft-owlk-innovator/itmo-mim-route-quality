"""Районы Санкт-Петербурга: полигоны и определение района по координатам.
Только стандартная библиотека. Координаты WGS84 (как в GTFS и OSM).

    from rq.districts import Districts, district_for_stop
    d = Districts.load("data/spb_districts.geojson")
    d.at(59.9398, 30.3146)                 # 'Центральный район'  (порядок: lat, lon)
    district_for_stop(feed.stops["S2"], d) # район по строке stops.txt

Поддерживаются Polygon и MultiPolygon, дырки (анклавы) учитываются.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

DISTRICTS_PATH = Path('data/spb_districts.geojson')


def _iter_polygons(geom: dict):
    """Геометрия GeoJSON -> список полигонов [внешнее кольцо, дырка, ...]."""
    t = geom.get("type")
    if t == "Polygon":
        yield geom["coordinates"]
    elif t == "MultiPolygon":
        yield from geom["coordinates"]
    elif t == "GeometryCollection":
        for g in geom.get("geometries", []):
            yield from _iter_polygons(g)


def _ring(raw) -> list[tuple[float, float]]:
    return [(float(p[0]), float(p[1])) for p in raw]  # (lon, lat)


def _in_ring(x: float, y: float, ring) -> bool:
    """Трассировка луча вправо; точка на границе — как повезёт (см. fallback)."""
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y):
            x_cross = xi + (y - yi) * (xj - xi) / (yj - yi)
            if x < x_cross:
                inside = not inside
        j = i
    return inside


class District:
    def __init__(self, name: str, polygons):
        self.name = name
        self.polygons = [[_ring(r) for r in poly] for poly in polygons]
        self.bboxes = [self._bbox(poly[0]) for poly in self.polygons]
        self.bbox = (
            min(b[0] for b in self.bboxes), min(b[1] for b in self.bboxes),
            max(b[2] for b in self.bboxes), max(b[3] for b in self.bboxes),
        )

    @staticmethod
    def _bbox(ring):
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        return min(xs), min(ys), max(xs), max(ys)

    def contains(self, lat: float, lon: float) -> bool:
        x, y = lon, lat
        for poly, (x0, y0, x1, y1) in zip(self.polygons, self.bboxes):
            if not (x0 <= x <= x1 and y0 <= y <= y1):
                continue  # дешёвая отсечка по bbox
            if _in_ring(x, y, poly[0]) and not any(_in_ring(x, y, h) for h in poly[1:]):
                return True
        return False

    def distance_m(self, lat: float, lon: float) -> float:
        """Приблизительное расстояние до границы района в метрах (локальная плоскость)."""
        kx = 111320.0 * math.cos(math.radians(lat))
        ky = 110574.0
        px, py = lon * kx, lat * ky
        best = float("inf")
        for poly in self.polygons:
            for ring in poly:
                for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
                    ax, ay = x1 * kx, y1 * ky
                    bx, by = x2 * kx, y2 * ky
                    dx, dy = bx - ax, by - ay
                    len2 = dx * dx + dy * dy
                    t = 0.0 if len2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len2))
                    best = min(best, math.hypot(px - (ax + t * dx), py - (ay + t * dy)))
        return best


class Districts:
    def __init__(self, features):
        self.districts: list[District] = []
        for f in features:
            props = f.get("properties", {})
            name = props.get("name") or props.get("district") or props.get("NAME") or ""
            polygons = list(_iter_polygons(f.get("geometry") or {}))
            if name and polygons:
                self.districts.append(District(name, polygons))
        if not self.districts:
            raise ValueError("В файле нет ни одного полигона района")

    @classmethod
    def load(cls) -> "Districts":
        data = json.loads(DISTRICTS_PATH.read_text(encoding="utf-8"))
        features = data["features"] if data.get("type") == "FeatureCollection" else [data]
        return cls(features)

    @property
    def names(self) -> list[str]:
        return [d.name for d in self.districts]

    def at(self, lat: float, lon: float) -> str | None:
        for d in self.districts:
            x0, y0, x1, y1 = d.bbox
            if x0 <= lon <= x1 and y0 <= lat <= y1 and d.contains(lat, lon):
                return d.name
        return None

    def nearest(self, lat: float, lon: float, max_m: float = 1500.0):
        """Ближайший район в пределах max_m: (имя, метры) или (None, None)."""
        dlat = max_m / 110574.0
        dlon = max_m / (111320.0 * max(math.cos(math.radians(lat)), 0.01))
        best_name, best_d = None, float("inf")
        for d in self.districts:
            x0, y0, x1, y1 = d.bbox
            if not (x0 - dlon <= lon <= x1 + dlon and y0 - dlat <= lat <= y1 + dlat):
                continue
            dist = d.distance_m(lat, lon)
            if dist < best_d:
                best_name, best_d = d.name, dist
        if best_name is not None and best_d <= max_m:
            return best_name, best_d
        return None, None

    def for_stop(self, stop: dict, fallback_m: float = 0.0):
        """(район, способ, метры). Способ: inside / nearest / outside / no_coords / bad_coords."""
        try:
            lat = float(stop.get("stop_lat") or "")
            lon = float(stop.get("stop_lon") or "")
        except (TypeError, ValueError):
            return "", "no_coords", None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
            return "", "bad_coords", None
        name = self.at(lat, lon)
        if name:
            return name, "inside", 0.0
        if fallback_m > 0:
            name, dist = self.nearest(lat, lon, fallback_m)
            if name:
                return name, "nearest", round(dist, 1)
        return "", "outside", None


def district_for_stop(stop: dict, districts: Districts, fallback_m: float = 1000.0) -> str:
    """Район Санкт-Петербурга для остановки (строка stops.txt) или '' если не определён."""
    return districts.for_stop(stop, fallback_m)[0]


if __name__ == "__main__":
    import sys
    d = Districts.load(sys.argv[1])
    print(d.at(float(sys.argv[2]), float(sys.argv[3])))