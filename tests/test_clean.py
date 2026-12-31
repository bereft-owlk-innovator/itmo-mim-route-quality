import zipfile

import pytest

from rq import DEFAULT_POLICY, feed as feed_module, load_feed
from rq.clean import LOG_NAME, OPEN_END_DATE, clean_feed, read_log, summarize

FILES = {
    "stops.txt": "stop_id,stop_name\nA,a\nB,b\nC,c\n",
    "routes.txt": "route_id,route_short_name\nR1,1\nR2,2\n",
    "calendar.txt": (
        "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        "WD,1,1,1,1,1,0,0,20261101,20190101\n"
        "WE,0,0,0,0,0,1,1,20261101,20261231\n"
    ),
    "calendar_dates.txt": "service_id,date,exception_type\nWE,20261104,1\n",
    "trips.txt": (
        "route_id,service_id,trip_id,direction_id\n"
        "R1,WD,ok,0\n"
        "R1,WD,empty,0\n"
        "R1,WD,copy,0\n"
        "R1,WD,later,0\n"
        "R1,WD,other_dir,1\n"
        "R1,WE,other_service,0\n"
        "R2,WD,other_route,0\n"
        "R2,WD,tpl,0\n"
    ),
    "stop_times.txt": (
        "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "ok,08:00:00,08:00:00,A,1\n"
        "ok,08:05:00,08:05:00,B,2\n"
        # тот же рейс, строки записаны в другом порядке
        "copy,08:05:00,08:05:00,B,2\n"
        "copy,08:00:00,08:00:00,A,1\n"
        "later,09:00:00,09:00:00,A,1\n"
        "later,09:05:00,09:05:00,B,2\n"
        "other_dir,08:00:00,08:00:00,A,1\n"
        "other_dir,08:05:00,08:05:00,B,2\n"
        "other_service,08:00:00,08:00:00,A,1\n"
        "other_service,08:05:00,08:05:00,B,2\n"
        "other_route,08:00:00,08:00:00,A,1\n"
        "other_route,08:05:00,08:05:00,B,2\n"
        "tpl,07:00:00,07:00:00,B,1\n"
        "tpl,07:10:00,07:10:00,C,2\n"
        "ghost,07:00:00,07:00:00,B,1\n"
        "ghost,07:10:00,07:10:00,C,2\n"
    ),
    "frequencies.txt": (
        "trip_id,start_time,end_time,headway_secs,exact_times\n"
        "tpl,07:00:00,10:00:00,600,0\n"
        "empty,07:00:00,10:00:00,600,0\n"
        "copy,07:00:00,10:00:00,600,0\n"
        "nowhere,07:00:00,10:00:00,600,0\n"
    ),
}


def write_feed(path, files=FILES):
    path.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (path / name).write_text(text, encoding="utf-8")
    return path


def lines(path):
    return (path / "trips.txt").read_text(encoding="utf-8").splitlines()


@pytest.fixture
def src(tmp_path):
    return write_feed(tmp_path / "src")


def test_rules_drop_and_fix_only_what_they_describe(src, tmp_path):
    dst = tmp_path / "clean"
    fixes = clean_feed(src, dst)

    assert {(f.rule, f.table, f.key) for f in fixes} == {
        ("calendar_open_end_date", "calendar.txt", "WD"),
        ("trip_without_stop_times", "trips.txt", "empty"),
        ("trip_duplicate", "trips.txt", "copy"),
        ("stop_times_orphan", "stop_times.txt", "ghost"),
        ("frequencies_orphan", "frequencies.txt", "empty"),
        ("frequencies_orphan", "frequencies.txt", "copy"),
        ("frequencies_orphan", "frequencies.txt", "nowhere"),
    }
    duplicate = next(f for f in fixes if f.rule == "trip_duplicate")
    assert "ok" in duplicate.detail and duplicate.route_id == "R1"

    kept = [row.split(",")[2] for row in lines(dst)[1:]]
    assert kept == ["ok", "later", "other_dir", "other_service", "other_route", "tpl"]
    assert "copy" not in (dst / "stop_times.txt").read_text() and "ghost" not in (dst / "stop_times.txt").read_text()
    assert (dst / "frequencies.txt").read_text().splitlines() == [
        "trip_id,start_time,end_time,headway_secs,exact_times", "tpl,07:00:00,10:00:00,600,0"]
    calendar = (dst / "calendar.txt").read_text().splitlines()
    assert calendar[1].endswith(f"20261101,{OPEN_END_DATE}") and calendar[2].endswith("20261101,20261231")
    assert (dst / "stops.txt").read_text() == FILES["stops.txt"]
    assert (dst / "calendar_dates.txt").read_text() == FILES["calendar_dates.txt"]


def test_clean_feed_is_usable_with_spec_calendar(src, tmp_path):
    clean_feed(src, tmp_path / "clean")
    feed = load_feed(DEFAULT_POLICY, tmp_path / "clean")
    day = feed.parse_date("2026-11-16")  # понедельник
    assert feed.active_trips(day) == ["ok", "later", "other_dir", "other_route", "tpl"]
    assert load_feed(DEFAULT_POLICY, src).active_trips(day) == []


def test_clean_is_reproducible_and_leaves_archive_untouched(src, tmp_path):
    archive = tmp_path / "feed.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for name, text in FILES.items():
            z.writestr(f"feed/{name}", text)
    before = archive.read_bytes()

    first, second = tmp_path / "first", tmp_path / "second"
    clean_feed(archive, first)
    clean_feed(archive, second)

    assert archive.read_bytes() == before
    assert sorted(p.name for p in first.iterdir()) == sorted(p.name for p in second.iterdir())
    for path in first.iterdir():
        assert path.read_bytes() == (second / path.name).read_bytes()
    assert (first / "trips.txt").read_text() == (tmp_path / "src" / "trips.txt").read_text().replace(
        "R1,WD,empty,0\n", "").replace("R1,WD,copy,0\n", "")


def test_rerun_replaces_previous_result_without_leftovers(src, tmp_path):
    dst = tmp_path / "clean"
    clean_feed(src, dst)
    (dst / "stale.txt").write_text("x")
    clean_feed(src, dst)
    assert not (dst / "stale.txt").exists()
    assert not (tmp_path / "clean.tmp").exists()


def test_clean_input_gives_empty_log_and_same_data(tmp_path):
    files = {
        "stops.txt": FILES["stops.txt"],
        "routes.txt": FILES["routes.txt"],
        "trips.txt": "route_id,service_id,trip_id,direction_id\nR1,WE,ok,0\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                          "ok,25:00:00,25:00:00,A,1\nok,25:05:00,25:05:00,B,2\n",
        "calendar.txt": FILES["calendar.txt"].split("WD")[0] + "WE,0,0,0,0,0,1,1,20261101,20261231\n",
    }
    src = write_feed(tmp_path / "src", files)
    assert clean_feed(src, tmp_path / "clean") == []
    for name, text in files.items():
        assert (tmp_path / "clean" / name).read_text() == text
    assert not (tmp_path / "clean" / "frequencies.txt").exists()


def test_log_file_and_summary(src, tmp_path):
    fixes = clean_feed(src, tmp_path / "clean")
    logged = read_log(tmp_path / "clean" / LOG_NAME)
    assert sorted(logged, key=repr) == sorted(fixes, key=repr)
    summary = {(row[0], row[2]): row[3:] for row in summarize(logged)}
    assert summary[("trip_duplicate", "drop")] == [1, 1, 1]
    assert summary[("frequencies_orphan", "drop")] == [3, 2, 1]
    assert summary[("calendar_open_end_date", "fix")] == [1, None, None]


def test_load_feed_sources(src, tmp_path, monkeypatch):
    clean_feed(src, tmp_path / "clean")
    monkeypatch.setitem(feed_module.SOURCES, "clean", tmp_path / "clean")
    monkeypatch.setitem(feed_module.SOURCES, "raw", src)
    assert "copy" not in load_feed(DEFAULT_POLICY).trips
    assert "copy" not in load_feed(DEFAULT_POLICY, "clean").trips
    clean = load_feed("clean")
    assert clean.path == tmp_path / "clean"
    assert not clean.expand_frequencies
    assert "copy" not in clean.trips
    with pytest.raises(TypeError, match="дважды"):
        load_feed("clean", "raw")
    assert "copy" in load_feed(DEFAULT_POLICY, "raw").trips

    monkeypatch.setitem(feed_module.SOURCES, "clean", tmp_path / "missing")
    with pytest.raises(FileNotFoundError, match="t1_clean"):
        load_feed(DEFAULT_POLICY)
    with pytest.raises(FileNotFoundError, match="t1_clean"):
        load_feed("clean")
