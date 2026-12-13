from collections import Counter, defaultdict
from itertools import groupby
from operator import itemgetter

from rq.qa.problems import Problem


CHECKS = {
    "duplicate_rows": (
        "Дубли строк по trip_id, stop_sequence, stop_id, arrival и departure",
        "Повтор записи при выгрузке",
        "Не считать второе такое же событие в T3; исходник не менять",
    ),
    "equal_departures": (
        "Одинаковые отправления разных рейсов в одной области сравнения",
        "Дубль рейса или действительно одновременные отправления",
        "Удалять только доказанные полные дубли по действующему правилу очистки",
    ),
    "near_departures": (
        "Отправления разных рейсов с разницей 1–60 секунд в одной области сравнения",
        "Рейсы идут парами или у одного рейса есть почти точная копия",
        "Не объединять автоматически",
    ),
    "sequence_gap": (
        "Строка с первым вхождением очередного stop_sequence после скачка более чем на 1",
        "Разреженная нумерация или пропуск записи",
        "Оставить: GTFS допускает непоследовательные номера",
    ),
    "sequence_repeat": (
        "Все строки с повтором ключа (trip_id, stop_sequence)",
        "Дубль либо неоднозначность порядка остановок",
        "Не перенумеровывать без сверки с первоисточником",
    ),
    "time_decreases": (
        "Отправление раньше прибытия или время раньше предыдущего известного времени",
        "Сбой выгрузки или записи перехода через полночь",
        "Не прибавлять 24 часа автоматически; разбирать затронутые рейсы",
    ),
    "arrival_missing": (
        "Пустое arrival_time", "Неполное расписание, в том числе на промежуточных остановках",
        "Не подставлять вымышленные прибытия",
    ),
    "departure_missing": (
        "Пустое departure_time", "Неполное расписание, в том числе на промежуточных остановках",
        "Не брать строку как отправление в T3, даже если есть прибытие",
    ),
}


def _near(blocks, mark):
    # Два прохода: для каждого события ищем отличающийся trip_id
    # на строго меньшем или строго большем времени.
    # Достаточно знать два последних различных trip_id.
    for ordered in (blocks, reversed(blocks)):
        latest = {}
        for time, trip_ids in ordered:
            for tid in trip_ids:
                other_time = next(
                    (t for other, t in reversed(latest.items()) if other != tid), None
                )
                if other_time is not None and abs(time - other_time) <= 60:
                    mark(tid)
            for tid in trip_ids:
                latest.pop(tid, None)
                latest[tid] = time
                if len(latest) > 2:
                    del latest[next(iter(latest))]


def check_stop_times(feed, *, examples=None):
    """Возвращает list[Problem]; examples заполняется максимум двумя trip_id на проверку."""
    counts = Counter()
    affected = defaultdict(set)

    def mark(code, tid, count=1):
        counts[code] += count
        affected[code].add(tid)

    by_route = defaultdict(list)
    stop_times = feed.stop_times
    for tid, rows in stop_times.items():
        trip = feed.trips.get(tid)
        if trip is not None:
            by_route[trip["route_id"]].append(tid)

        for _, count in Counter(rows).items():
            if count > 1:
                mark("duplicate_rows", tid, count)

        previous_seq = previous_time = None
        for seq, block in groupby(rows, key=lambda r: r.seq):
            seq_rows = list(block)
            if previous_seq is not None and seq > previous_seq + 1:
                mark("sequence_gap", tid)
            previous_seq = seq
            repeated = len(seq_rows) > 1
            if repeated:
                mark("sequence_repeat", tid, len(seq_rows))
                previous_time = None  # не предполагаем порядок внутри одинакового seq

            for row in seq_rows:
                arr, dep = row.arr, row.dep
                if arr is None:
                    mark("arrival_missing", tid)
                if dep is None:
                    mark("departure_missing", tid)
                times = [t for t in (arr, dep) if t is not None]
                within_row = arr is not None and dep is not None and dep < arr
                between_rows = (
                    not repeated and previous_time is not None
                    and any(t < previous_time for t in times)
                )
                if within_row or between_rows:
                    mark("time_decreases", tid)
                if not repeated and times:
                    previous_time = times[-1]  # пустые строки не обрывают сравнение

    # Индекс отправлений держим в памяти по одному маршруту.
    for tids in by_route.values():
        groups = defaultdict(list)
        for tid in tids:
            trip = feed.trips[tid]
            direction = trip.get("direction_id", "")
            if direction not in ("0", "1"):
                continue
            for row in stop_times[tid][:-1]:  # конечная не считается отправлением
                if row.dep is not None:
                    groups[direction, trip["service_id"], row.stop_id].append((row.dep, tid))

        for events in groups.values():
            if len(events) < 2:
                continue
            blocks = []
            for time, block in groupby(sorted(events), key=itemgetter(0)):
                ids = [tid for _, tid in block]
                blocks.append((time, ids))
                if len(set(ids)) > 1:
                    for tid in ids:
                        mark("equal_departures", tid)

            # _near может обнаружить одну строку с обеих сторон. Для records
            # считаем её один раз: в каждом направлении ведём индекс события
            # (время, trip_id, номер вхождения), а не только trip_id.
            near_blocks = [
                (time, [(tid, time, index) for index, tid in enumerate(ids)])
                for time, ids in blocks
            ]
            near = _near_events(near_blocks)
            for tid, _, _ in near:
                mark("near_departures", tid)

    result = []
    for code, (description, _, _) in CHECKS.items():
        ids = affected[code]
        known = ids & feed.trips.keys()
        routes = {feed.trips[tid]["route_id"] for tid in known}
        problem_id = f"stop_times_{code}"
        result.append(Problem(problem_id, description, "stop_times row",
                              counts[code], len(known), len(routes)))
        if examples is not None:
            examples[problem_id] = sorted(ids)[:2]
    return result


def _near_events(blocks):
    marked = set()
    for ordered in (blocks, reversed(blocks)):
        latest = {}
        for time, events in ordered:
            for event in events:
                tid = event[0]
                other = next(
                    (t for key, t in reversed(latest.items()) if key != tid), None
                )
                if other is not None and 1 <= abs(time - other) <= 60:
                    marked.add(event)
            for tid, _, _ in events:
                latest.pop(tid, None)
                latest[tid] = time
                if len(latest) > 2:
                    del latest[next(iter(latest))]
    return marked


def stop_times_report(problems, examples):
    lines = [
        "| Проверка | Записей | Рейсов | Маршрутов | Примеры `trip_id` | Возможная причина | Решение |",
        "|---|---:|---:|---:|---|---|---|",
    ]
    for p in problems:
        code = p.problem_id.removeprefix("stop_times_")
        _, hypothesis, decision = CHECKS[code]
        ids = ", ".join(f"`{tid}`" for tid in examples[p.problem_id]) or "—"
        lines.append(
            f"| {p.description} | {p.records} | {p.trips} | {p.routes} | "
            f"{ids} | {hypothesis} | {decision} |"
        )
    return "\n".join(lines)
