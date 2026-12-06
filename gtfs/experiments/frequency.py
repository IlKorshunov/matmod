"""Задание 6. Сравнение показателей с частотой движения."""
import pandas as pd
from scipy.stats import spearmanr

from gtfs.config import RES, AM
from gtfs.presentation.output import tex
from gtfs.schedule import all_lines_table, all_points_table, own_lines, ref_stops, sched


# ================================================================ задание 6
def task6():
    schedule, clusters = sched()
    reference = ref_stops(schedule)
    district_lines = own_lines(schedule)
    window_start, window_end = AM
    directions = all_lines_table(schedule, reference[reference.index.isin(district_lines.index)], window_start, window_end)
    stops = all_points_table(schedule, clusters.index[clusters.district != ""], window_start, window_end)
    directions.to_csv(RES / "t6_lines_all.csv")
    stops.join(clusters[["name", "district"]]).rename_axis("c").to_csv(RES / "t6_points_all.csv")

    correlations = []
    for table, frequency, indicators in [
        (directions, "рейсов/ч", ["EW, мин", "W90, мин", "η"]),
        (stops, "отпр./ч", ["S1, мин", "S2"]),
    ]:
        for indicator in indicators:
            correlation = spearmanr(table[frequency], table[indicator], nan_policy="omit")[0]
            correlations.append({"показатель": indicator, "объектов": int(table[indicator].count()),
                                 "ранговая корреляция с отпр./ч": correlation})
    tex(pd.DataFrame(correlations), "t6_baseline", "lrr", digits=3)
    print("Направлений с η < 0.9:", int((directions["η"] < 0.9).sum()), "из", directions["η"].count())
    # где порядок объектов расходится сильнее всего
    stops = stops.dropna(subset=["S1, мин"]).copy()
    stops["ранг по отпр./ч"] = stops["отпр./ч"].rank(ascending=False).astype(int)
    stops["ранг по S1"] = stops["S1, мин"].rank().astype(int)
    ranked_stops = stops.assign(точка=clusters.name[stops.index].str.title().str[:36].values, район=clusters.district[stops.index].str[:5].values + ".", сдвиг=stops["ранг по S1"] - stops["ранг по отпр./ч"])
    ranked = ranked_stops.sort_values("сдвиг")
    pick = pd.concat([ranked.head(3), ranked.tail(3)])
    tex(pick.rename(columns={"маршрутов": "направлений"})[["точка", "район", "отпр./ч", "направлений", "целей", "S1, мин", "ранг по отпр./ч", "ранг по S1"]],
        "t6_rank", "p{6.2cm}lrrrrrr", digits={"отпр./ч": 0, "S1, мин": 1})
