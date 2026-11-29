"""Задания 3 и 4. Ожидание на маршрутах и остановках."""
from __future__ import annotations

import numpy as np
import pandas as pd
from gtfs.analysis import metrics as m
from gtfs.analysis import net
from gtfs.analysis import metric_validation as validation
from gtfs.analysis.passenger_models import compare_arrivals

from gtfs.experiments.config import WD, WE, H, AM, WINDOWS, ROUTES, HEADWAY_EXAMPLES, STOPS
from gtfs.experiments.output import INK, BLUE, ORANGE, plt, tex, save
from gtfs.experiments.schedule import sched, point, ids, ref_stops, route_row


# ================================================================ задание 3
def synthetic_table():
    rows = []
    for name, t, want in validation.ROUTE_CASES:
        got = validation.route_values(t)
        rows.append({"объект": "маршрут", "расписание": name, "ожидали (EW; η; W90)": fmt(want), "получили": fmt(got)})
    for name, shift, want in validation.STOP_CASES:
        rows.append({"объект": "остановка", "расписание": "два маршрута по 10 мин, " + name, "ожидали (EW; η; W90)": fmt(want), "получили": fmt(validation.stop_values(shift))})
    for slack, want in validation.TRANSFER_CASES:
        rows.append({"объект": "пересадка", "расписание": f"оба по 10 мин, стык через 5 мин, запас {slack} мин (EJ; ожидание; σ)", "ожидали (EW; η; W90)": fmt(want), "получили": fmt(validation.transfer_values(slack))})
    tex(pd.DataFrame(rows), "t3_synthetic", "lp{7.6cm}ll")


def fmt(v):
    return "; ".join("—" if np.isnan(x) else f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",") for x in v)


def task3():
    synthetic_table()
    rows, day_rows = [], []
    ref = ref_stops(sched()[0])                                  # опорные остановки фиксируем по будням
    for day, dname in [(WD, "будни"), (WE, "суббота")]:
        S, _ = sched(day)
        for line in ROUTES:
            for wname, (a, b) in WINDOWS.items():
                rows.append({"направление": line, "день": dname, "окно": wname, **route_row(S, line, ref[line], a, b)})
            e = S.at(line, ref[line])
            day_rows.append({"направление": line, "день": dname, "опорная остановка": S.stops.name[ref[line]].title(), "рейсов за сутки": len(e),
                             "η за 06–23": m.efficiency(e.dep.values, 6 * H, 23 * H),
                             "η к плану": m.efficiency(e.dep.values, 6 * H, 23 * H, S.trips.plan.reindex(e.trip_id).values)})
    r = pd.DataFrame(rows)
    wide = r.pivot(index=["направление", "окно"], columns="день", values=["рейсов/ч", "EW, мин", "η", "W90, мин"])
    wide = wide.reindex([(l, w) for l in ROUTES for w in WINDOWS])
    wide.columns = [f"{a} ({b[:3]})" for a, b in wide.columns]
    tex(wide.reset_index(), "t3_routes", "ll" + "r" * 8, digits={c: 3 if c.startswith("η") else 1 for c in wide.columns})
    tex(pd.DataFrame(day_rows).query("день == 'будни'").drop(columns="день"), "t3_plan", "lp{5.6cm}rrr", digits=3)

    # рисунок: интервалы в течение суток против планового интервала из frequencies.txt
    S, _ = sched()
    ref = ref_stops(S)
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.1), sharey=False)
    for ax, line in zip(axes, HEADWAY_EXAMPLES):
        e = S.at(line, ref[line])
        t, plan = e.dep.values, S.trips.plan.reindex(e.trip_id).values
        ax.plot(t[1:] / H, np.diff(t) / 60, color=BLUE, lw=1.2, drawstyle="steps-pre", label="интервал по расписанию")
        ax.plot(t[1:] / H, plan[1:] / 60, color=ORANGE, lw=1.2, ls="--", label="план (frequencies.txt)")
        for a, b in WINDOWS.values():
            ax.axvspan(a / H, b / H, color="#f0efec", zorder=0)
        ax.set_title(line.split("/")[0], fontsize=8, color=INK, loc="left")
        ax.set_xlabel("время суток, ч")
        ax.set_xlim(5, 25), ax.set_xticks([6, 12, 18, 24])
        ax.set_ylim(0, None)
    axes[0].set_ylabel("интервал, мин")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=2, fontsize=7, bbox_to_anchor=(0.5, 1.08))
    save(fig, "f3_headways")
    arrival_model_table(S, ref)


def arrival_model_table(S, reference):
    """Сравнение двух моделей на утренних отправлениях семи направлений."""
    rows = []
    for line in ROUTES:
        departures = S.at(line, reference[line]).dep.values
        profile = compare_arrivals(departures, *AM)
        rows.append({
            "направление": line,
            "M1 равн., мин": profile.uniform_mean / 60,
            "M1 под рейс, мин": profile.planned_mean / 60 if profile.planned_mean is not None else np.nan,
            "M1 смесь, мин": profile.mixed_mean / 60,
            "M3 равн., мин": profile.uniform_w90 / 60,
            "M3 смесь, мин": profile.mixed_w90 / 60,
            "η": profile.eta,
        })
    tex(pd.DataFrame(rows), "t3_arrival_models", "lrrrrrr", digits=2)


# ================================================================ задание 4
def task4():
    S, C = sched()
    rows = []
    for district, name in STOPS:
        c = point(S, C, district, name)
        for wname, (a, b) in WINDOWS.items():
            r = net.stop_metrics(S, c, a, b)
            rows.append({"точка": name.title()[:34], "район": district[:5] + ".", "окно": wname[:4], "направлений": r["lines"], "целей": r["targets"],
                         "отпр./ч": r["dep_h"], "S1, мин": r["S1"] / 60, "без объед., мин": r["S1_one"] / 60, "S2": r["S2"]})
    t = pd.DataFrame(rows)
    tex(t, "t4_stops", "p{5.2cm}llrrrrrr", digits={"отпр./ч": 0, "S1, мин": 1, "без объед., мин": 1, "S2": 2})

    # рисунок: слева «гантели» S1 без объединения -> с объединением (утро), справа — «паровозик» на одной остановке
    am = t[t.окно == "утро"].iloc[::-1]
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(7.2, 3.0), gridspec_kw={"width_ratios": [1.15, 1], "wspace": 0.28})
    y = np.arange(len(am))
    ax.hlines(y, am["S1, мин"], am["без объед., мин"], color="#b9b8b2", lw=2, zorder=1)
    ax.scatter(am["без объед., мин"], y, color=ORANGE, s=22, zorder=2, label="лучший одиночный маршрут")
    ax.scatter(am["S1, мин"], y, color=BLUE, s=22, zorder=2, label="S1: все попутные вместе")
    for yi, (s1, s2) in enumerate(zip(am["без объед., мин"], am["S2"])):
        ax.text(s1 + 0.35, yi, f"S2 = {s2:.2f}".replace(".", ","), va="center", fontsize=7, color=INK)
    ax.set_yticks(y, [f"{n[:26]} ({d})" for n, d in zip(am.точка, am.район)], fontsize=7, color=INK)
    ax.set_xlabel("среднее ожидание до цели, мин (утро 07–10)")
    ax.set_xlim(0, am["без объед., мин"].max() + 5)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower left", bbox_to_anchor=(-0.02, 1.0), ncol=2, fontsize=7, handletextpad=0.2, columnspacing=1)
    c = point(S, C, "Колпинский", "МЕТАЛЛОСТРОЙ, ПЕТРОЗАВОДСКОЕ ШОССЕ, УГОЛ ЦЕНТРАЛЬНОЙ УЛ.")
    by = net.stop_metrics(S, c, *AM)["by_target"]
    target = by[by.eta == by.eta.min()].index[0]
    d = net.direct(S, ids(S, c), ids(S, target))
    d = d[(d.dep >= 7 * H) & (d.dep < 8.5 * H)]
    order = list(d.line.value_counts().index)
    for k, line in enumerate(order):
        bx.vlines(d.dep[d.line == line] / H, k - 0.32, k + 0.32, color=BLUE, lw=1.4)
    bx.vlines(d.dep / H, len(order) - 0.32, len(order) + 0.32, color=INK, lw=1.0)
    bx.set_yticks(range(len(order) + 1), [x.split("/")[0] for x in order] + ["все вместе"], fontsize=7, color=INK)
    bx.set_xlabel("время отправления, ч")
    bx.set_title(f"Металлострой → {C.name[target].title().strip()[:24]}: η = {by.eta.min():.2f}".replace(".", ","), fontsize=8, color=INK, loc="left")
    print(f"рисунок f4: {len(d)} рейсов {d.line.nunique()} направлений с 7:00 до 8:30 до цели «{C.name[target]}»")
    bx.grid(axis="y", visible=False)
    save(fig, "f4_stops")
