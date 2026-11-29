"""Задание 1. Аудит фида и сравнение политик очистки."""
from __future__ import annotations

import datetime as dt
import numpy as np
import pandas as pd
from gtfs.feed import clean
from gtfs.analysis import metrics as m

from gtfs.paths import FEED, RES
from gtfs.experiments.config import WD, AM
from gtfs.experiments.output import tex
from gtfs.experiments.schedule import raw_feed


# ================================================================ задание 1
NOTES = {  # код: (как обнаружена, гипотеза о причине, решение)
    "P1": ("сравнение start_date и end_date", "поле end_date не заполняется при выгрузке (константа 30.12.2019)", "исправить: end_date игнорируется"),
    "P2": ("даты calendar_dates против start_date сервиса", "общий справочник праздников с 2010 г. приписан каждому сервису", "оставить: лишние строки не мешают"),
    "P3": ("доля рейсов, стартующих в «своём» окне; отношение фактического интервала к headway_secs", "frequencies хранит плановый интервал периода суток, а не шаблон рейса", "исправить: не размножать, использовать как план"),
    "P4": ("trip_id без строк stop_times", "«обратное» направление кольцевых маршрутов создано формально", "отбросить"),
    "P5": ("совпадение маршрута, направления, сервиса и подписи по крайним остановкам и временам", "повтор при выгрузке или сдвоенный выпуск", "отбросить лишние копии"),
    "P7": ("секунды в departure_time равны нулю", "расписание составляется с точностью до минуты", "оставить; учесть как шум ±30 с"),
    "P7b": ("arrival_time < departure_time на первой остановке", "в прибытии записан конец предыдущего рейса (отстой)", "оставить: с первой остановки берём отправление"),
    "P7c": ("длина перегона по shape_dist_traveled / время", "минимальный шаг времени 1 мин на длинном перегоне", "оставить; вес ребра графа — медиана"),
    "P8": ("число значений direction_id у маршрута", "кольцевые и односторонние маршруты", "оставить; направление — вершина графа"),
    "P9": ("strip и upper меняют название", "ручной ввод названий, отдельные stop_id по видам транспорта", "исправить: нормализация и объединение в точки"),
    "P10": ("route_type против transport_type", "вид транспорта хранится в нестандартном поле", "исправить: читать transport_type"),
    "P10a": ("повторы route_short_name", "нумерация автобусов, троллейбусов и трамваев независима", "исправить: ключ — route_id, имя — вид + номер"),
    "P11": ("символ «Ð» в названии перевозчика", "UTF-8 прочитан как Latin-1 и сохранён повторно", "оставить: в расчётах не участвует"),
}


def task1():
    raw = raw_feed()
    v = clean.version(FEED)
    v["ссылка"] = "github.com/deevroman/ru-gtfs/releases/tag/latest (актив ru-spb-feed.zip от 2026-11-11)"
    v["получен"] = "2026-11-16"
    tex(pd.DataFrame({"параметр": list(v), "значение": [str(x) for x in v.values()]}), "t1_version", "lp{11.5cm}")
    tex(pd.DataFrame({"таблица": [k for k in clean.TABLES if k in raw], "строк": [len(raw[k]) for k in clean.TABLES if k in raw]}), "t1_sizes", "lr")
    p = clean.problems(raw)
    p.to_csv(RES / "t1_problems_full.csv", index=False)
    main = p[p.код.isin(NOTES)].copy()
    for i, col in enumerate(["как обнаружена", "гипотеза о причине", "решение"]):
        main[col] = main.код.map(lambda c: NOTES[c][i])
    main["затронуто"] = main.затронуто.astype(str) + " " + main.единицы
    tex(main[["код", "проблема", "как обнаружена", "затронуто", "гипотеза о причине", "решение"]], "t1_problems",
        "lp{3.0cm}p{3.1cm}p{2.3cm}p{3.3cm}p{2.8cm}")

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
