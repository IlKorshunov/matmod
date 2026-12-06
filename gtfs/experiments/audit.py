"""Задание 1. Версия фида и сравнение политик очистки."""
from __future__ import annotations

import datetime as dt
import numpy as np
import pandas as pd
from gtfs.feed import clean
from gtfs.analysis import metrics as m

from gtfs.paths import FEED
from gtfs.config import WD, AM
from gtfs.presentation.output import tex
from gtfs.schedule import raw_feed


# ================================================================ задание 1
def task1():
    raw = raw_feed()
    v = clean.version(FEED)
    v["ссылка"] = "github.com/deevroman/ru-gtfs/releases/tag/latest (актив ru-spb-feed.zip от 2026-11-11)"
    v["получен"] = "2026-11-16"
    tex(pd.DataFrame({"параметр": list(v), "значение": [str(x) for x in v.values()]}), "t1_version", "lp{11.5cm}")
    tex(pd.DataFrame({"таблица": [k for k in clean.TABLES if k in raw], "строк": [len(raw[k]) for k in clean.TABLES if k in raw]}), "t1_sizes", "lr")
    # сравнение политик: календарь (3 варианта) x frequencies (план / размножение) x дубли
    t_all, line = clean.trip_table(raw), "Тб22/0"
    rows = []
    for label, cal, expand, dedupe in [("A. буквально по спецификации", "strict", True, False),
                                       ("B. end_date игнорируется, frequencies размножаются", "open_end", True, True),
                                       ("C. только недельный шаблон, frequencies — план", "pattern", False, True),
                                       ("D. принятая: start_date соблюдается, frequencies — план, дубли склеены", "open_end", False, True),
                                       ("E. как D, но дубли оставлены", "open_end", False, False)]:
        row = {"политика": label}
        for day in [dt.date(2026, 11, 2), WD]:
            t = t_all[t_all.service_id.isin(clean.active_services(raw, day, cal))]
            t = t[~t.duplicated(clean.DUP_KEY)] if dedupe else t
            starts = clean.expanded_starts(t) if expand else t.t0.values
            one = t[t.line == line]
            s1 = clean.expanded_starts(one) if expand else one.t0.values
            row[f"рейсов {day:%d.%m}"] = len(starts)
            row[f"EW {line} {day:%d.%m}, мин"] = m.mean_wait(s1, *AM) / 60
            if day == WD:
                row[f"η {line} {day:%d.%m}"] = m.efficiency(s1, *AM)
                row["медиана рейсов на маршрут"] = float(t.assign(k=1).groupby("route_id").k.sum().median()) if not expand else \
                    float(pd.Series([len(clean.expanded_starts(g)) for _, g in t.groupby("route_id")]).median()) if len(t) else np.nan
        rows.append(row)
    tex(pd.DataFrame(rows), "t1_policies", "p{5.4cm}rrrrrr", digits={"η Тб22/0 16.11": 3, "медиана рейсов на маршрут": 0})

    f = t_all.dropna(subset=["plan"]).sort_values(["line", "service_id", "t0"])
    gap = f.groupby(["line", "service_id", "f0"]).t0.diff()
    print(f"frequencies: медиана (фактический интервал / headway_secs) = {(gap / f.plan).median():.3f}; "
          f"рейсов с записью {len(f)}, записей на рейс не больше {raw['frequencies'].trip_id.value_counts().max()}, exact_times: {raw['frequencies'].exact_times.unique()}")
