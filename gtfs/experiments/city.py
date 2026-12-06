"""Задание 7. Расчёт показателей для всего города."""
from __future__ import annotations

from gtfs.analysis import net

from gtfs.config import TABLE_DIR, AM
from gtfs.output import save_table
from gtfs.schedule import sched, all_lines_table, all_points_table


# ================================================================ бонусы
def task7():
    schedule, clusters = sched()
    window_start, window_end = AM
    # --- показатели для всей сети города: все направления (остановка в середине маршрута) и все точки
    ls = net.line_stops(schedule).sort_values(["line", "seq"])
    mid = ls.groupby("line").stop_id.agg(lambda stop_ids: stop_ids.iloc[len(stop_ids) // 2])
    Lt = all_lines_table(schedule, mid, window_start, window_end)
    Lt["вид"] = Lt.index.str.extract(r"^(Тб|Тм|А)")[0].map({"А": "автобус", "Тб": "троллейбус", "Тм": "трамвай"}).values
    Lt.to_csv(TABLE_DIR / "t7_city_lines.csv")
    trip_count = Lt["рейсов/ч"] * 3
    by_mode = Lt.assign(trip_count=trip_count, lost=trip_count * (1 - Lt["η"])).groupby("вид")
    city = by_mode.agg(**{"направлений": ("trip_count", "size"), "рейсов/ч, медиана": ("рейсов/ч", "median"), "EW, мин, медиана": ("EW, мин", "median"),
                    "η, медиана": ("η", "median"), "η, 10-й процентиль": ("η", lambda values: values.quantile(0.1))}).reset_index()
    city["η < 0,9, % направлений"] = (100 * by_mode["η"].apply(lambda values: (values < 0.9).mean())).values
    city["«потерянные» рейсы, %"] = (100 * by_mode.lost.sum() / by_mode.trip_count.sum()).values
    save_table(city, "t7_city")
    Pt = all_points_table(schedule, clusters.index, window_start, window_end).join(clusters[["name", "district", "lat", "lon"]])
    Pt.rename_axis("c").to_csv(TABLE_DIR / "t7_city_points.csv")
    Pt["часть города"] = Pt.district.where(Pt.district != "", "остальной город")
    gp = Pt.groupby("часть города")
    save_table(gp.agg(**{"точек": ("S2", "size"), "S1, мин, медиана": ("S1, мин", "median"), "S2, медиана": ("S2", "median"),
                  "S2 < 0,8, % точек": ("S2", lambda values: 100 * (values < 0.8).mean()), "выигрыш объединения, мин": ("S1, мин", lambda values: (Pt.loc[values.index, "без объед., мин"] - values).median())}).reset_index(),
        "t7_points")
