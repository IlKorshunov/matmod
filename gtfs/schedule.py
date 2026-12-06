"""Расписание, выбор объектов и расчёт сводок по окну."""
from __future__ import annotations

import pandas as pd
from gtfs.feed import clean
from gtfs.analysis import metrics
from gtfs.analysis import net

from gtfs.config import DISTRICTS, WD, SECONDS_PER_HOUR


_schedules = {}


def sched(day=WD) -> tuple[clean.Sched, pd.DataFrame]:
    """Очищенное расписание суток и таблица точек (кластеров остановок)."""
    if day not in _schedules:
        schedule = clean.clean(day)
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
