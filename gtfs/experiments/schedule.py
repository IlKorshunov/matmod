"""Расписание, выбор объектов и расчёт сводок по окну."""
from __future__ import annotations

from functools import lru_cache

import pandas as pd
from gtfs.feed import clean
from gtfs.analysis import metrics as m
from gtfs.analysis import net

from gtfs.paths import FEED, DISTRICTS
from gtfs.experiments.config import WD, H


@lru_cache(maxsize=1)
def raw_feed():
    """Возвращает исходные таблицы закреплённого фида."""
    return clean.load(FEED)


_schedules = {}


def sched(day=WD) -> tuple[clean.Sched, pd.DataFrame]:
    """Очищенное расписание суток и таблица точек (кластеров остановок)."""
    if day not in _schedules:
        S = clean.clean(raw_feed(), day)
        _schedules[day] = S, net.add_clusters(S, DISTRICTS)
    return _schedules[day]


def point(S, C, district, name) -> int:
    """Точка по названию и району; если одноимённых несколько — та, где больше отправлений."""
    cand = C.index[(C.district == district) & (C.name == name)]
    return int(S.ev[S.ev.c.isin(cand)].c.value_counts().idxmax())


def ids(S, c) -> set:
    return set(S.stops.index[S.stops.c == c])


def ref_stops(S) -> pd.Series:
    """Опорная остановка направления для показателей маршрута: средняя из его остановок в своих районах."""
    ls = net.line_stops(S).sort_values(["line", "seq"])
    own = ls[ls.stop_id.isin(S.stops.index[S.stops.district != ""])]
    return own.groupby("line").stop_id.agg(lambda s: s.iloc[len(s) // 2] if len(s) >= 2 else None).dropna()


def route_row(S, line, stop, a, b) -> dict:
    e = S.at(line, stop)
    t = e.dep.values
    n = int(((t >= a) & (t < b)).sum())
    return {"рейсов/ч": n / (b - a) * H, "EW, мин": m.mean_wait(t, a, b) / 60, "η": m.efficiency(t, a, b),
            "W90, мин": m.wait_quantile(t, a, b) / 60}


def own_lines(S) -> pd.Series:
    """Направления своих районов (не меньше двух остановок в районе) и «домашний» район каждого."""
    ls = net.line_stops(S).merge(S.stops[["district"]], left_on="stop_id", right_index=True)
    k = ls[ls.district != ""].groupby(["line", "district"]).size().unstack(fill_value=0)
    return k[(k >= 2).any(axis=1)].idxmax(axis=1)


def all_lines_table(S, ref, a, b) -> pd.DataFrame:
    return pd.DataFrame([{"направление": line, **route_row(S, line, stop, a, b)} for line, stop in ref.items()]).set_index("направление")


def all_points_table(S, points, a, b) -> pd.DataFrame:
    rows = []
    for c in points:
        r = net.stop_metrics(S, c, a, b)
        rows.append({"c": c, "S1, мин": r["S1"] / 60, "S2": r["S2"], "без объед., мин": r["S1_one"] / 60, "маршрутов": r["lines"], "целей": r["targets"], "отпр./ч": r["dep_h"]})
    return pd.DataFrame(rows).set_index("c")
