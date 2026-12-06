"""Искусственные расписания и записанные заранее прогнозы для заданий 3–5."""
from itertools import count
from types import SimpleNamespace

import numpy as np
import pandas as pd
from gtfs.analysis import metrics, net
from gtfs.boundary_values.parameters import (FIRST_LEG_TIME, SCHEDULE_END, SECOND_LEG_TIME, SECONDS_PER_MINUTE, STOP_TRAVEL_TIME, TRANSFER_GAP, TRANSFER_SCHEDULE_END, WINDOW_MINUTES)
from gtfs.config import JCAP


def regular_departures(headway, start=0, end=SCHEDULE_END):
    """Создать отправления с заданным шагом в минутах на полуинтервале [start, end)."""
    return np.arange(start, end, headway, dtype=float)


ROUTE_CASES = [
    ("ровно каждые 10 мин", regular_departures(10), (5.0, 1.0, 9.0)),
    ("парами: интервалы 1 и 19 мин", np.sort(np.r_[regular_departures(20), regular_departures(20) + 1]), (9.05, 0.552, 17.0)),
    ("каждые 5 мин с провалом 30 мин", np.r_[regular_departures(5, 0, 16), regular_departures(5, 45)], (8.75, 0.490, 24.0)),
    ("ровно каждые 12 мин", regular_departures(12), (6.0, 1.0, 10.8)),
    ("один рейс на 30-й минуте", np.array([30.0]), (37.5, np.nan, 60.0)),
    ("пустое расписание", np.array([]), (60.0, np.nan, 60.0)),
    ("два рейса в одну минуту, затем через 30", np.array([30.0, 30.0, 60.0]), (15.0, 0.5, 27.0)),
]
STOP_CASES = [
    ("сдвиг 5 мин (идеальное чередование)", 5, (2.5, 1.0)),
    ("сдвиг 1 мин («паровозик»)", 1, (4.1, 0.610)),
    ("сдвиг 0 (приходят одновременно)", 0, (5.0, 0.5)),
]
TRANSFER_CASES = [(3, (30.0, 2.0, 0.6)), (5, (30.0, 0.0, 1.0)), (7, (40.0, 8.0, -0.6))]


def route_values(departures, window_start=0.0, window_end=WINDOW_MINUTES):
    """M1 и M3 в минутах, M2 безразмерен. Отправления и границы окна заданы в минутах от общего начала отсчёта."""
    departures = np.asarray(departures, dtype=float) * SECONDS_PER_MINUTE
    start_seconds, end_seconds = window_start * SECONDS_PER_MINUTE, window_end * SECONDS_PER_MINUTE
    return (metrics.mean_wait(departures, start_seconds, end_seconds) / SECONDS_PER_MINUTE, metrics.efficiency(departures, start_seconds, end_seconds), metrics.wait_quantile(departures, start_seconds, end_seconds) / SECONDS_PER_MINUTE)


def stop_summary(services):
    """Каждый элемент задаёт цель и минуты отправления одного направления с общей остановки."""
    rows = []
    trip_ids = count()
    for line, (target, departures) in enumerate(services):
        for minute in departures:
            trip_id = next(trip_ids)
            rows.append((trip_id, line, 0, minute * SECONDS_PER_MINUTE, False))
            rows.append((trip_id, line, target, (minute + STOP_TRAVEL_TIME) * SECONDS_PER_MINUTE, True))
    events = pd.DataFrame(rows, columns=["trip_id", "line", "cluster_id", "dep", "last"])
    return net.stop_metrics(SimpleNamespace(ev=events), 0, 0, WINDOW_MINUTES * SECONDS_PER_MINUTE)


def stop_values(shift):
    summary = stop_summary([(1, regular_departures(10)), (1, regular_departures(10) + shift)])
    return summary["S1"] / SECONDS_PER_MINUTE, summary["S2"]


def transfer_values(slack, *, first_headway=10, first_ride=FIRST_LEG_TIME, second_headway=10,
                    second_offset=FIRST_LEG_TIME + TRANSFER_GAP, second_ride=SECOND_LEG_TIME):
    """Два периодических маршрута. Все параметры в минутах, offset отсчитан от начала часа."""
    first_departures = regular_departures(first_headway) * SECONDS_PER_MINUTE
    first_arrivals = first_departures + first_ride * SECONDS_PER_MINUTE
    next_departures = regular_departures(second_headway, second_offset - second_headway, TRANSFER_SCHEDULE_END) * SECONDS_PER_MINUTE
    legs = first_departures, first_arrivals, next_departures, next_departures + second_ride * SECONDS_PER_MINUTE, slack * SECONDS_PER_MINUTE
    final_arrivals, waits = metrics.connect(*legs)
    window_end = WINDOW_MINUTES * SECONDS_PER_MINUTE
    return (metrics.mean_time(first_departures, final_arrivals, 0, window_end, cap=JCAP) / SECONDS_PER_MINUTE,
            metrics.mean_over_passengers(first_departures, final_arrivals, waits, 0, window_end) / SECONDS_PER_MINUTE, metrics.sync_index(*legs, 0, window_end))


def synthetic_results():
    """Выдаёт название, показатели, численный прогноз и результат каждой проверки до округления."""
    for name, departures, expected in ROUTE_CASES:
        yield name, "M1; M2; M3", expected, route_values(departures)
    for name, shift, expected in STOP_CASES:
        yield name, "S1; S2", expected, stop_values(shift)
    for slack, expected in TRANSFER_CASES:
        name = f"Пересадка: стык {TRANSFER_GAP} мин, запас {slack} мин"
        yield name, "T1; ожидание; T2", expected, transfer_values(slack)


def synthetic_table():
    """Четыре колонки для отчёта. Округление применяется только при выводе."""
    def format_values(values):
        return "; ".join("—" if np.isnan(value) else f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",") for value in values)

    rows = [(name, indicators, format_values(expected), format_values(actual))
            for name, indicators, expected, actual in synthetic_results()]
    return pd.DataFrame(rows, columns=["Расписание", "Показатели", "Предсказано", "Получено"])
