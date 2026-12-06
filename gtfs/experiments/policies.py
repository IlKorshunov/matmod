"""Задание 1. Версия фида и сравнение политик очистки."""
from __future__ import annotations

import datetime as dt
import numpy as np
import pandas as pd
import psycopg
from psycopg import sql
from gtfs.feed import clean
from gtfs.analysis import metrics

from gtfs.config import FEED, WD, AM
from gtfs.presentation.output import tex


# ================================================================ задание 1
def task1():
    feed_version = clean.version(FEED)
    feed_version["ссылка"] = "github.com/deevroman/ru-gtfs/releases/tag/latest (актив ru-spb-feed.zip от 2026-11-11)"
    feed_version["получен"] = "2026-11-16"
    tex(pd.DataFrame({"параметр": list(feed_version), "значение": [str(value) for value in feed_version.values()]}), "t1_version", "lp{11.5cm}")
    with psycopg.connect(dbname=clean.SOURCE_DB) as source, psycopg.connect(dbname=clean.MODEL_DB) as model:
        sizes = [source.execute(sql.SQL("SELECT count(*) FROM lab.{}").format(sql.Identifier(table))).fetchone()[0]
                 for table in clean.TABLES]
        tex(pd.DataFrame({"таблица": clean.TABLES, "строк": sizes}), "t1_sizes", "lr")
        before, after = clean.trip_table(source), clean.trip_table(model)
        calendars = {(policy, day): clean.active_services(source, day, policy)
                     for policy in ("strict", "pattern", "open_end") for day in (dt.date(2026, 11, 2), WD)}
        for day in (dt.date(2026, 11, 2), WD): calendars["model", day] = clean.active_services(model, day, "strict")
        frequency_info = source.execute("""
            SELECT max(records), array_agg(DISTINCT exact_times)
            FROM (SELECT exact_times, count(*) OVER (PARTITION BY trip_id) AS records FROM lab.frequencies) AS windows
        """).fetchone()
    line = "Тб22/0"
    rows = []
    for label, cal, expand, dedupe in [("A. буквально по спецификации", "strict", True, False),
                                       ("B. end_date игнорируется, frequencies размножаются", "open_end", True, True),
                                       ("C. только недельный шаблон, frequencies — план", "pattern", False, True),
                                       ("D. принятая: start_date соблюдается, frequencies — план, дубли склеены", "model", False, True),
                                       ("E. как D, но дубли оставлены", "model", False, False)]:
        row = {"политика": label}
        for day in [dt.date(2026, 11, 2), WD]:
            trips = after if dedupe else before
            trips = trips[trips.service_id.isin(calendars[cal, day])]
            starts = clean.expanded_starts(trips) if expand else trips.t0.values
            one = trips[trips.line == line]
            s1 = clean.expanded_starts(one) if expand else one.t0.values
            row[f"рейсов {day:%d.%m}"] = len(starts)
            row[f"EW {line} {day:%d.%m}, мин"] = metrics.mean_wait(s1, *AM) / 60
            if day == WD:
                row[f"η {line} {day:%d.%m}"] = metrics.efficiency(s1, *AM)
                row["медиана рейсов на маршрут"] = float(trips.groupby("route_id").size().median()) if not expand else \
                    float(pd.Series([len(clean.expanded_starts(route_trips)) for _, route_trips in trips.groupby("route_id")]).median()) if len(trips) else np.nan
        rows.append(row)
    tex(pd.DataFrame(rows), "t1_policies", "p{5.4cm}rrrrrr", digits={"η Тб22/0 16.11": 3, "медиана рейсов на маршрут": 0})

    frequency_trips = before.dropna(subset=["plan"]).sort_values(["line", "service_id", "t0"])
    gap = frequency_trips.groupby(["line", "service_id", "f0"]).t0.diff()
    print(f"frequencies: медиана (фактический интервал / headway_secs) = {(gap / frequency_trips.plan).median():.3f}; "
          f"рейсов с записью {len(frequency_trips)}, записей на рейс не больше {frequency_info[0]}, exact_times: {frequency_info[1]}")
