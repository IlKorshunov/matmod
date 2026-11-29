"""Задание 7. Расчёт показателей для всего города."""
from __future__ import annotations

from gtfs.analysis import net

from gtfs.paths import RES
from gtfs.experiments.config import AM
from gtfs.experiments.output import tex
from gtfs.experiments.schedule import sched, all_lines_table, all_points_table
from gtfs.presentation.city_map import make_map


# ================================================================ бонусы
def task7():
    S, C = sched()
    a, b = AM
    # --- показатели для всей сети города: все направления (остановка в середине маршрута) и все точки
    ls = net.line_stops(S).sort_values(["line", "seq"])
    mid = ls.groupby("line").stop_id.agg(lambda s: s.iloc[len(s) // 2])
    Lt = all_lines_table(S, mid, a, b)
    Lt["вид"] = Lt.index.str.extract(r"^(Тб|Тм|А)")[0].map({"А": "автобус", "Тб": "троллейбус", "Тм": "трамвай"}).values
    Lt.to_csv(RES / "t7_city_lines.csv")
    n = Lt["рейсов/ч"] * 3
    g = Lt.assign(n=n, lost=n * (1 - Lt["η"])).groupby("вид")
    city = g.agg(**{"направлений": ("n", "size"), "рейсов/ч, медиана": ("рейсов/ч", "median"), "EW, мин, медиана": ("EW, мин", "median"),
                    "η, медиана": ("η", "median"), "η, 10-й процентиль": ("η", lambda s: s.quantile(0.1))}).reset_index()
    city["η < 0,9, % направлений"] = (100 * g["η"].apply(lambda s: (s < 0.9).mean())).values
    city["«потерянные» рейсы, %"] = (100 * g.lost.sum() / g.n.sum()).values
    tex(city, "t7_city", "lrrrrrrr", digits={"η, медиана": 3, "η, 10-й процентиль": 3, "рейсов/ч, медиана": 1, "EW, мин, медиана": 1, "η < 0,9, % направлений": 1, "«потерянные» рейсы, %": 1})
    Pt = all_points_table(S, C.index, a, b).join(C[["name", "district", "lat", "lon"]])
    Pt.to_csv(RES / "t7_city_points.csv")
    Pt["часть города"] = Pt.district.where(Pt.district != "", "остальной город")
    gp = Pt.groupby("часть города")
    tex(gp.agg(**{"точек": ("S2", "size"), "S1, мин, медиана": ("S1, мин", "median"), "S2, медиана": ("S2", "median"),
                  "S2 < 0,8, % точек": ("S2", lambda s: 100 * (s < 0.8).mean()), "выигрыш объединения, мин": ("S1, мин", lambda s: (Pt.loc[s.index, "без объед., мин"] - s).median())}).reset_index(),
        "t7_points", "lrrrrr", digits={"S2, медиана": 3, "S1, мин, медиана": 1, "S2 < 0,8, % точек": 1, "выигрыш объединения, мин": 2})

    make_map(Pt, net.stop_graph(S))
