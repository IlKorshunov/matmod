"""Сборка автономной карты из городских точек и перегонов."""
from __future__ import annotations

import numpy as np
import pandas as pd
import json
from gtfs.analysis import net

from gtfs.paths import DISTRICTS, RES, SOURCE
from gtfs.experiments.schedule import sched

from .html import embedded_json


def make_map(Pt: pd.DataFrame, edges: pd.DataFrame):
    """Записывает автономную карту с остановками, перегонами и границами районов."""
    points = [[int(i), round(lat, 5), round(lon, 5), str(name).title(),
               None if pd.isna(s1) else round(s1, 2), None if pd.isna(s2) else round(s2, 3),
               round(dep, 1), int(count), district if isinstance(district, str) else ""]
              for i, lat, lon, name, s1, s2, dep, count, district in
              zip(Pt.index, Pt.lat, Pt.lon, Pt.name, Pt["S1, мин"], Pt.S2, Pt["отпр./ч"], Pt.маршрутов, Pt.district)]
    links = edges[["u", "v"]].to_numpy(dtype=int)
    # У карты общий штрих для обоих направлений перегона.
    links = np.unique(np.sort(links, axis=1), axis=0).tolist()
    geo = json.loads(DISTRICTS.read_text(encoding="utf-8"))
    data = embedded_json({"points": points, "edges": links, "geo": geo})
    template = (SOURCE / "city-map.html").read_text(encoding="utf-8")
    (RES / "map.html").write_text(template.replace("__CITY_DATA__", data), encoding="utf-8")
    print(f"== карта results/map.html: {len(points)} точек")


def rebuild_map():
    """Пересобирает карту по сохранённым метрикам города и графу буднего дня."""
    S, C = sched()
    points = pd.read_csv(RES / "t7_city_points.csv", index_col="c")
    if not points.index.is_unique or not points.index.equals(C.index) or not points.name.equals(C.name):
        raise ValueError("Таблица города устарела. Пересчитайте python run.py 7")
    points = points.drop(columns=["district", "lat", "lon"]).join(C[["district", "lat", "lon"]])
    make_map(points, net.stop_graph(S))
