"""Расписание, выбор объектов и расчёт сводок по окну."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import pandas as pd
import psycopg
from gtfs.analysis import metrics
from gtfs.analysis import net

from gtfs.config import DISTRICTS, MODEL_DB, WD, SECONDS_PER_HOUR


def read_table(connection, query, parameters=()) -> pd.DataFrame:
    """Читает результат SQL порциями, сохраняя порядок строк и названия столбцов."""
    with connection.cursor(name="model_rows", binary=True) as cursor:
        cursor.execute(query, parameters)
        columns = [field.name for field in cursor.description]
        batches = []
        while records := cursor.fetchmany(100_000):
            batches.append(pd.DataFrame.from_records(records, columns=columns))
    return pd.concat(batches, ignore_index=True) if batches else pd.DataFrame(columns=columns)


def active_services(connection, day: dt.date, calendar: str = "open_end") -> set[str]:
    """Дни недели и исключения из SQL. strict учитывает обе даты, pattern — только неделю."""
    if calendar not in {"strict", "open_end", "pattern"}: raise ValueError(calendar)
    result = connection.execute("""
        (SELECT service_id FROM lab.calendar
         WHERE get_bit(week_mask, %s) = 1 AND (%s = 'pattern' OR start_date <= %s)
           AND (%s <> 'strict' OR end_date IS NULL OR end_date >= %s)
         UNION SELECT service_id FROM lab.calendar_dates WHERE date = %s AND exception_type = 1)
        EXCEPT SELECT service_id FROM lab.calendar_dates WHERE date = %s AND exception_type = 2
    """, (day.weekday(), calendar, day, calendar, day, day, day))
    return {row[0] for row in result}


def trip_table(connection) -> pd.DataFrame:
    """Рейсы с посещениями, время первого выезда и плановый интервал. Время в секундах."""
    trips = read_table(connection, """
        SELECT trip_id, route_id, service_id, direction_id, transport_type, route_short_name,
               extract(epoch FROM first_departure)::float8 AS t0, headway_secs::float8 AS plan,
               extract(epoch FROM start_time)::float8 AS f0, extract(epoch FROM end_time)::float8 AS f1
        FROM lab.trips JOIN lab.trip_summary USING (trip_id) JOIN lab.routes USING (route_id)
        LEFT JOIN (SELECT DISTINCT ON (trip_id) trip_id, headway_secs, start_time, end_time
                   FROM lab.frequencies ORDER BY trip_id, start_time) AS first_window USING (trip_id)
        ORDER BY trip_id
    """).set_index("trip_id")
    kind = trips.transport_type.map({"bus": "А", "tram": "Тм", "trolley": "Тб"}).fillna("?")
    trips["line"] = kind + trips.route_short_name + "/" + trips.direction_id.fillna(0).astype(int).astype(str)
    return trips


@dataclass
class Sched:
    """Очищенное расписание одних суток обслуживания."""
    day: dt.date
    ev: pd.DataFrame       # события: trip_id, line, stop_id, seq, arr, dep (секунды от начала суток обслуживания)
    trips: pd.DataFrame    # индекс trip_id: route_id, direction_id, line, t0, plan (плановый интервал из frequencies)
    stops: pd.DataFrame    # индекс stop_id: name, lat, lon

    def at(self, line: str, stop_id: str) -> pd.DataFrame:
        """Отправления направления line с остановки (без прибытий на конечную), по времени."""
        departures = self.ev[(self.ev.line == line) & (self.ev.stop_id == stop_id) & ~self.ev["last"]]
        return departures.sort_values("dep")


def load_schedule(day: dt.date) -> Sched:
    """Читает расписание выбранного дня из очищенной базы. Время в секундах от начала суток."""
    with psycopg.connect(dbname=MODEL_DB) as connection:
        trips = trip_table(connection)
        trips = trips[trips.service_id.isin(active_services(connection, day, "strict"))]
        events = read_table(connection, """
            SELECT trip_id, stop_id, stop_sequence AS seq,
                   extract(epoch FROM coalesce(arrival_time, departure_time))::float8 AS arr,
                   extract(epoch FROM coalesce(departure_time, arrival_time))::float8 AS dep
            FROM lab.stop_times WHERE trip_id = ANY(%s) AND coalesce(departure_time, arrival_time) IS NOT NULL
            ORDER BY trip_id, stop_sequence
        """, (trips.index.tolist(),))
        stops = read_table(connection, """
            SELECT stop_id, stop_name AS name, stop_lat::float8 AS lat, stop_lon::float8 AS lon
            FROM lab.stops ORDER BY stop_id
        """).set_index("stop_id")
    events["line"] = trips.line.reindex(events.trip_id).values
    events["last"] = events.trip_id.ne(events.trip_id.shift(-1))
    return Sched(day, events, trips[["route_id", "direction_id", "line", "t0", "plan"]], stops)


_schedules = {}


def sched(day=WD) -> tuple[Sched, pd.DataFrame]:
    """Очищенное расписание суток и таблица точек (кластеров остановок)."""
    if day not in _schedules:
        schedule = load_schedule(day)
        _schedules[day] = schedule, net.add_clusters(schedule, DISTRICTS)
    return _schedules[day]


def point(schedule, clusters, district, name) -> int:
    """Точка по названию и району; если одноимённых несколько — та, где больше отправлений."""
    cand = clusters.index[(clusters.district == district) & (clusters.name == name)]
    return int(schedule.ev[schedule.ev.cluster_id.isin(cand)].cluster_id.value_counts().idxmax())


def ids(schedule, cluster_id) -> set:
    return set(schedule.stops.index[schedule.stops.cluster_id == cluster_id])


def ref_stops(schedule) -> pd.Series:
    """Опорная остановка направления для показателей маршрута: средняя из его остановок в своих районах."""
    ls = net.line_stops(schedule).sort_values(["line", "seq"])
    own = ls[ls.stop_id.isin(schedule.stops.index[schedule.stops.district != ""])]
    return own.groupby("line").stop_id.agg(lambda stop_ids: stop_ids.iloc[len(stop_ids) // 2] if len(stop_ids) >= 2 else None).dropna()


def route_row(schedule, line, stop, window_start, window_end) -> dict:
    events = schedule.at(line, stop)
    departures = events.dep.values
    departure_count = int(((departures >= window_start) & (departures < window_end)).sum())
    return {"рейсов/ч": departure_count / (window_end - window_start) * SECONDS_PER_HOUR, "EW, мин": metrics.mean_wait(departures, window_start, window_end) / 60, "η": metrics.efficiency(departures, window_start, window_end),
            "W90, мин": metrics.wait_quantile(departures, window_start, window_end) / 60}


def own_lines(schedule) -> pd.Series:
    """Направления своих районов (не меньше двух остановок в районе) и «домашний» район каждого."""
    ls = net.line_stops(schedule).merge(schedule.stops[["district"]], left_on="stop_id", right_index=True)
    stops_by_district = ls[ls.district != ""].groupby(["line", "district"]).size().unstack(fill_value=0)
    return stops_by_district[(stops_by_district >= 2).any(axis=1)].idxmax(axis=1)


def all_lines_table(schedule, ref, window_start, window_end) -> pd.DataFrame:
    return pd.DataFrame([{"направление": line, **route_row(schedule, line, stop, window_start, window_end)} for line, stop in ref.items()]).set_index("направление")


def all_points_table(schedule, points, window_start, window_end) -> pd.DataFrame:
    rows = []
    for cluster_id in points:
        summary = net.stop_metrics(schedule, cluster_id, window_start, window_end)
        rows.append({"cluster_id": cluster_id, "S1, мин": summary["S1"] / 60, "S2": summary["S2"], "без объед., мин": summary["S1_one"] / 60, "маршрутов": summary["lines"], "целей": summary["targets"], "отпр./ч": summary["dep_h"]})
    return pd.DataFrame(rows).set_index("cluster_id")
