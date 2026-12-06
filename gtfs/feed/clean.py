"""Суточное расписание из PostgreSQL и сравнение политик на двух версиях фида."""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg

SOURCE_DB = os.getenv("GTFS_SOURCE_DB", "gtfs_task1")
MODEL_DB = os.getenv("GTFS_MODEL_DB", "gtfs_task1_clean")
TABLES = ["agency", "routes", "trips", "stop_times", "stops", "calendar", "calendar_dates", "frequencies"]


def read_table(connection, query, parameters=()) -> pd.DataFrame:
    """Читает результат SQL порциями, сохраняя порядок строк и названия столбцов."""
    with connection.cursor(name="model_rows", binary=True) as cursor:
        cursor.execute(query, parameters)
        columns = [field.name for field in cursor.description]
        batches = []
        while records := cursor.fetchmany(100_000):
            batches.append(pd.DataFrame.from_records(records, columns=columns))
    return pd.concat(batches, ignore_index=True) if batches else pd.DataFrame(columns=columns)


def version(path) -> dict:
    """Размер, SHA-256 и дата сборки исходного архива для паспорта фида."""
    path = Path(path)
    with zipfile.ZipFile(path) as archive:
        built = max(entry.date_time[:3] for entry in archive.infolist())
    return {"файл": path.name, "размер, байт": path.stat().st_size,
            "SHA-256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "собран (дата файлов в архиве)": dt.date(*built).isoformat()}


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


def clean(day: dt.date) -> Sched:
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


def _frequency_starts(frequencies):
    """Генерирует старты для каждой записи с плановым интервалом."""
    return (np.arange(start_time, end_time, headway) for start_time, end_time, headway in zip(frequencies.f0, frequencies.f1, frequencies.plan))


def expanded_starts(trips: pd.DataFrame) -> np.ndarray:
    """Времена начала рейсов, если понимать frequencies.txt буквально (рейс — шаблон, повторяется с headway)."""
    frequency_trips = trips.dropna(subset=["plan"])
    return np.concatenate([trips.t0[trips.plan.isna()].values, *_frequency_starts(frequency_trips)])
