"""Задание 6. Проверки показателей и сравнение с частотой."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from gtfs.feed import clean
from gtfs.analysis import metrics as m
from gtfs.analysis import net
from gtfs.analysis import metric_validation as validation

from gtfs.paths import DISTRICTS, RES
from gtfs.experiments.config import WD, H, AM, ROUTES, STOPS
from gtfs.experiments.output import tex
from gtfs.experiments.schedule import raw_feed, sched, point, ref_stops, route_row, own_lines, all_lines_table, all_points_table


# ================================================================ задание 6
def task6():
    S, C = sched()
    raw = raw_feed()
    ref = ref_stops(S)
    a, b = AM

    # --- свойства
    prop = validation.property_checks()
    rows = [{"свойство": r["свойство"], "как проверено": "2000 случ. расписаний", "результат": "выполнено" if r.iloc[1] == 1 else f"нарушено в {100 * (1 - r.iloc[1]):.0f}% испытаний"} for _, r in prop.iterrows()]
    reg = np.arange(0, 3601, 600.0)
    rows.append({"свойство": "контрпример к монотонности η: ровные 10 мин + рейс на 15-й минуте", "как проверено": "расчёт",
                 "результат": f"η: 1 → {m.efficiency(np.r_[reg, 900.0], 0, H):.3f}, EW: 5 → {m.mean_wait(np.r_[reg, 900.0], 0, H) / 60:.2f} мин".replace(".", ",")})
    s1_before, s1_after = m.mean_wait(reg, 0, H) / 60, (m.mean_wait(reg, 0, H) + m.mean_wait(np.array([1800.0]), 0, H)) / 120
    rows.append({"свойство": "добавление рейса не увеличивает S1: к остановке с одной целью (10 мин) добавлен один рейс до новой цели", "как проверено": "расчёт",
                 "результат": f"нарушено: S1 {s1_before:.1f} → {s1_after:.2f} мин".replace(".", ",")})
    # переименование идентификаторов и перемешивание строк на реальном фиде
    rng = np.random.default_rng(1)
    r2 = {k: (v.copy() if isinstance(v, pd.DataFrame) else v) for k, v in raw.items()}
    for t in ["trips", "stop_times", "frequencies"]:
        r2[t]["trip_id"] = "t" + r2[t].trip_id.str[::-1]
    for t in ["stops", "stop_times"]:
        r2[t]["stop_id"] = "s" + r2[t].stop_id.str[::-1]
    r2["stop_times"] = r2["stop_times"].sample(frac=1, random_state=1)
    r2["trips"] = r2["trips"].sample(frac=1, random_state=2)
    S2 = clean.clean(clean.prepare(r2), WD)
    C2 = net.add_clusters(S2, DISTRICTS)
    same_route = all(np.allclose(list(route_row(S, l, ref[l], a, b).values()), list(route_row(S2, l, "s" + ref[l][::-1], a, b).values()), equal_nan=True) for l in ROUTES)
    p1, p2 = point(S, C, *STOPS[0]), point(S2, C2, *STOPS[0])
    m1, m2 = net.stop_metrics(S, p1, a, b), net.stop_metrics(S2, p2, a, b)
    rows.append({"свойство": "реальный фид: trip_id и stop_id переименованы, строки перемешаны", "как проверено": f"{len(ROUTES)} маршрутов и точка «{STOPS[0][1].title()}»",
                 "результат": "значения совпали" if same_route and np.isclose(m1["S1"], m2["S1"]) and np.isclose(m1["S2"], m2["S2"]) else "ЗНАЧЕНИЯ РАЗОШЛИСЬ"})
    tex(pd.DataFrame(rows), "t6_properties", "p{8.8cm}p{3.6cm}p{3.9cm}")

    # --- сравнение с простым ориентиром: число отправлений в час
    home = own_lines(S)
    Lt = all_lines_table(S, ref[ref.index.isin(home.index)], a, b)
    Pt = all_points_table(S, C.index[C.district != ""], a, b)
    Lt.to_csv(RES / "t6_lines_all.csv"), Pt.join(C[["name", "district"]]).to_csv(RES / "t6_points_all.csv")
    sp = lambda x, y: spearmanr(x, y, nan_policy="omit")[0]
    cmp_ = pd.DataFrame([{"показатель": k, "объектов": int(t[k].notna().sum()), "ранговая корреляция с отпр./ч": sp(t["рейсов/ч" if t is Lt else "отпр./ч"], t[k])}
                         for t, ks in [(Lt, ["EW, мин", "W90, мин", "η"]), (Pt, ["S1, мин", "S2"])] for k in ks])
    tex(cmp_, "t6_baseline", "lrr", digits=3)
    ok = Lt.dropna()
    r2_ = np.corrcoef(np.log(ok["рейсов/ч"]), np.log(ok["EW, мин"]))[0, 1] ** 2
    print(f"маршруты: доля дисперсии log EW, объясняемая log(рейсов/ч): {r2_:.3f}; η < 0.9 у {(Lt['η'] < 0.9).sum()} из {Lt['η'].notna().sum()} направлений; min η = {Lt['η'].min():.3f}")
    # где порядок объектов расходится сильнее всего
    Pt = Pt.dropna(subset=["S1, мин"]).copy()
    Pt["ранг по отпр./ч"] = Pt["отпр./ч"].rank(ascending=False).astype(int)
    Pt["ранг по S1"] = Pt["S1, мин"].rank().astype(int)
    d = Pt.assign(точка=C.name[Pt.index].str.title().str[:36].values, район=C.district[Pt.index].str[:5].values + ".", сдвиг=Pt["ранг по S1"] - Pt["ранг по отпр./ч"])
    pick = pd.concat([d.sort_values("сдвиг").head(3), d.sort_values("сдвиг").tail(3)])
    tex(pick.rename(columns={"маршрутов": "направлений"})[["точка", "район", "отпр./ч", "направлений", "целей", "S1, мин", "ранг по отпр./ч", "ранг по S1"]],
        "t6_rank", "p{6.2cm}lrrrrrr", digits={"отпр./ч": 0, "S1, мин": 1})

    # --- неудобные случаи
    print("\n--- случай 1: один рейс в окне, цензурирование")
    one_departure = Lt[Lt["рейсов/ч"] == 1 / 3].sort_values("EW, мин", ascending=False)
    for line in [*one_departure.index[:1], "А396/0"]:
        t = S.at(line, ref[line]).dep.values
        print(line, "рейсов в окне", int(((t >= a) & (t < b)).sum()), {f"cap={c // 60}": round(m.mean_wait(t, a, b, c) / 60, 1) for c in [1800, 3600, 7200]}, "η", m.efficiency(t, a, b), "W90", m.wait_quantile(t, a, b) / 60)
    print("--- случай 2: дубли рейсов, если их не склеивать")
    Sd = clean.clean(raw, WD, dedupe=False)
    dup = Sd.trips[~Sd.trips.index.isin(S.trips.index)]
    for line in dup.line.unique():
        first = Sd.ev[(Sd.ev.line == line)].groupby("trip_id").dep.first().values
        clean_first = S.ev[(S.ev.line == line)].groupby("trip_id").dep.first().values
        print(line, "дублей", int((dup.line == line).sum()), "η за сутки с дублями", round(m.efficiency(first, 5 * H, 25 * H), 3), "без", round(m.efficiency(clean_first, 5 * H, 25 * H), 3))
    print("--- случай 3: зависимость η от опорной остановки (утро, свои направления)")
    e = S.ev[S.ev.line.isin(home.index) & ~S.ev["last"]]
    eta_by = e.groupby(["line", "stop_id"]).dep.agg(lambda x: m.efficiency(x.values, a, b)).dropna()
    spread = eta_by.groupby("line").agg(["min", "max", "size"]).assign(d=lambda t: t["max"] - t["min"]).sort_values("d")
    print(spread.d.describe().round(3).to_dict())
    print(spread.tail(4).round(3).to_string())
    print("--- случай 4: шум округления до минуты (±30 с), 300 повторов")
    for line in ROUTES[:5]:
        t = S.at(line, ref[line]).dep.values
        sims = np.array([[m.efficiency(x, a, b), m.mean_wait(x, a, b) / 60] for x in (t + rng.uniform(-30, 30, len(t)) for _ in range(300))])
        print(line, "η =", round(m.efficiency(t, a, b), 3), "с шумом", sims[:, 0].mean().round(3), "±", sims[:, 0].std().round(3), "| EW =", round(m.mean_wait(t, a, b) / 60, 2), "±", sims[:, 1].std().round(3))
