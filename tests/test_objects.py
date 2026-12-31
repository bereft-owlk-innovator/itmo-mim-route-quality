"""Регрессии для конфигурации, календаря T07 и отбора пар T16."""
import datetime as dt
from types import SimpleNamespace

import pytest
import yaml

from rq import DEFAULT_POLICY, load_feed
from rq.feed import RAW_FEED
from rq.objects import (
    check_t07, check_t16, load_objects, selected_days, selected_routes, selected_windows,
    stop_candidates, transfer_counter,
)
from rq.policy_compare import load_objects as load_comparison

from journey_fixtures import DAY, make_feed


@pytest.fixture
def cfg():
    return load_objects()


@pytest.fixture
def stops(cfg):
    return SimpleNamespace(stops={
        sid: {"district": spec["district"]} for spec in cfg["stops"].values() for sid in spec["stop_ids"]
    })


def test_shipped_routes_days_and_windows_match_calculations(cfg):
    comparison = load_comparison()
    feed = SimpleNamespace(routes=dict.fromkeys(("1732", "1128", "1062", "1063", "1810")))
    assert selected_routes(feed, cfg) == set(comparison.routes) == set(feed.routes)
    assert selected_days(cfg) == comparison.days == {"weekday": DAY, "weekend": dt.date(2026, 12, 12)}
    assert selected_windows(cfg) == comparison.windows == {
        "morning_peak": (7 * 3600, 10 * 3600), "midday": (11 * 3600, 15 * 3600),
    }


def test_route_ids_are_known_and_distinct(cfg):
    feed = SimpleNamespace(routes=dict.fromkeys(cfg["routes"]))
    cfg["routes"][0] = "unknown"
    with pytest.raises(ValueError, match="unknown"):
        selected_routes(feed, cfg)
    cfg["routes"][0] = cfg["routes"][1]
    with pytest.raises(ValueError, match="пяти"):
        selected_routes(feed, cfg)


@pytest.mark.parametrize("key", ["weekday", "weekend"])
def test_missing_day_stops_t07_and_comparison(cfg, tmp_path, key):
    del cfg["days"][key]
    path = tmp_path / "objects.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(ValueError, match=f"days.{key}"):
        check_t07(None, None, cfg)
    with pytest.raises(ValueError, match=f"days.{key}"):
        load_comparison(path)


@pytest.mark.parametrize("key,value", [
    ("weekday", "2026-12-12"), ("weekend", "2026-12-08"), ("weekend", None), ("weekend", ""),
])
def test_bad_day_type(cfg, key, value):
    cfg["days"][key] = value
    with pytest.raises(ValueError, match=f"days.{key}"):
        selected_days(cfg)


@pytest.mark.parametrize("bounds", [["11:00:00"], ["11:60:00", "15:00:00"], ["15:00:00", "11:00:00"]])
def test_bad_window(cfg, bounds):
    cfg["windows"]["midday"] = bounds
    with pytest.raises(ValueError, match="midday"):
        selected_windows(cfg)


def test_check_pairs_calls_t16_for_both_dates(cfg, stops):
    rows = check_t16(stops, cfg, lambda day, start, end: 1)
    assert len(rows) == 10
    assert {(r[0], r[1]) for r in rows} == {
        (pair, kind) for pair in ("p1", "p2", "p3", "p4", "p5") for kind in ("weekday", "weekend")
    }
    assert {r[0] for r in rows if r[-2]} == {"p5"}


@pytest.mark.parametrize("key", ["stops", "districts", "pairs"])
def test_missing_section_has_useful_error(cfg, stops, key):
    del cfg[key]
    with pytest.raises(ValueError, match=key):
        check_t16(stops, cfg)


@pytest.mark.parametrize("actual", ["Калининский район", "", None])
def test_false_outside_stop_rejected_before_graph_search(cfg, stops, actual):
    stops.stops["3288"]["district"] = actual
    with pytest.raises(ValueError, match="3288"):
        check_t16(stops, cfg, lambda *args: pytest.fail("Граф вызван до проверки районов"))


@pytest.mark.parametrize("selection", [{"stop_ids": ["a", "b"]}, {"pattern": "озерки"}])
def test_every_platform_is_checked_including_matches_by_name(selection):
    feed = SimpleNamespace(stops={
        "a": {"district": "A", "stop_name": "Озёрки"},
        "b": {"district": "B", "stop_name": "Озерки"},
    })
    with pytest.raises(ValueError, match="stop_id b"):
        stop_candidates(feed, {**selection, "district": "A"})


@pytest.mark.parametrize("minimum", [None, 0])
def test_no_path_or_direct_on_weekend_is_rejected(cfg, stops, minimum):
    with pytest.raises(ValueError, match="p1 2026-12-12"):
        check_t16(stops, cfg, lambda day, start, end: 1 if day == DAY else minimum)


def test_requires_a_real_external_destination(cfg, stops):
    cfg["pairs"][-1].update(to="parnas", outside=False)
    with pytest.raises(ValueError, match="вне районов"):
        check_t16(stops, cfg)


def test_graph_distance_counts_changes_and_respects_walking_limit(tmp_path):
    feed = make_feed(tmp_path / "feed", [
        ("A", [("O", "08:00:00"), ("X", "08:10:00")]),
        ("B", [("Y", "08:20:00"), ("Z", "08:30:00")]),
        ("C", [("Z", "08:40:00"), ("D", "08:50:00")]),
    ])
    for stop in feed.stops.values():
        stop["district"] = "A"
    cfg = {"districts": ["A"], "journeys": {"walk_radius_m": 150}}
    count = transfer_counter(feed, cfg)
    assert count(DAY, {"O"}, {"X"}) == 0
    assert count(DAY, {"O"}, {"Z"}) == 1  # переход X → Y, около 111 м
    assert count(DAY, {"O"}, {"D"}) == 2
    assert count(DAY, {"O", "Y"}, {"D"}) == 1
    cfg["journeys"]["walk_radius_m"] = 100
    assert transfer_counter(feed, cfg)(DAY, {"O"}, {"D"}) is None


@pytest.mark.skipif(not RAW_FEED.is_file(), reason="Нет зафиксированного GTFS")
def test_config_against_archived_routes_stops_and_calendar(cfg):
    raw = load_feed(DEFAULT_POLICY, "raw")
    for key in ("routes", "district_routes"):
        assert len(selected_routes(raw, cfg, key)) >= 5
    assert len(check_t16(raw, cfg, lambda *args: 1)) == 10
    # Проверка повторного выбора даты без чтения многомиллионного stop_times.
    clean = SimpleNamespace(trips={"t": {"route_id": "1128"}}, active_trips=lambda day: ["t"])
    check_t07(raw, clean, cfg)
    cfg["days"]["weekend"] = "2026-12-19"
    with pytest.raises(ValueError, match="T07: weekend"):
        check_t07(raw, clean, cfg)
