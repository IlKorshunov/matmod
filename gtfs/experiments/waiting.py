"""Задания 3 и 4. Ожидание на маршрутах и остановках."""
from __future__ import annotations

import numpy as np
import pandas as pd
from gtfs.analysis import metrics
from gtfs.analysis import net
from gtfs.analysis import examples
from gtfs.analysis.passenger_models import compare_arrivals

from gtfs.config import WD, WE, SECONDS_PER_HOUR, AM, WINDOWS, ROUTES, HEADWAY_EXAMPLES, STOPS
from gtfs.presentation.output import INK, BLUE, ORANGE, plt, tex, save
from gtfs.schedule import sched, point, ids, ref_stops, route_row


# ================================================================ задание 3
def synthetic_table():
    rows = []
    for name, departures, want in examples.ROUTE_CASES:
        got = examples.route_values(departures)
        rows.append({"объект": "маршрут", "расписание": name, "ожидали (EW; η; W90)": fmt(want), "получили": fmt(got)})
    for name, shift, want in examples.STOP_CASES:
        rows.append({"объект": "остановка", "расписание": "два маршрута по 10 мин, " + name, "ожидали (EW; η; W90)": fmt(want), "получили": fmt(examples.stop_values(shift))})
    for slack, want in examples.TRANSFER_CASES:
        rows.append({"объект": "пересадка", "расписание": f"оба по 10 мин, стык через 5 мин, запас {slack} мин (EJ; ожидание; σ)", "ожидали (EW; η; W90)": fmt(want), "получили": fmt(examples.transfer_values(slack))})
    tex(pd.DataFrame(rows), "t3_synthetic", "lp{7.6cm}ll")


def fmt(values):
    return "; ".join("—" if np.isnan(value) else f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",") for value in values)


def task3():
    synthetic_table()
    rows, day_rows = [], []
    ref = ref_stops(sched()[0])                                  # опорные остановки фиксируем по будням
    for day, dname in [(WD, "будни"), (WE, "суббота")]:
        schedule, _ = sched(day)
        for line in ROUTES:
            for wname, (window_start, window_end) in WINDOWS.items():
                rows.append({"направление": line, "день": dname, "окно": wname, **route_row(schedule, line, ref[line], window_start, window_end)})
            events = schedule.at(line, ref[line])
            day_rows.append({"направление": line, "день": dname, "опорная остановка": schedule.stops.name[ref[line]].title(), "рейсов за сутки": len(events),
                             "η за 06–23": metrics.efficiency(events.dep.values, 6 * SECONDS_PER_HOUR, 23 * SECONDS_PER_HOUR),
                             "η к плану": metrics.efficiency(events.dep.values, 6 * SECONDS_PER_HOUR, 23 * SECONDS_PER_HOUR, schedule.trips.plan.reindex(events.trip_id).values)})
    route_results = pd.DataFrame(rows)
    wide = route_results.pivot(index=["направление", "окно"], columns="день", values=["рейсов/ч", "EW, мин", "η", "W90, мин"])
    wide = wide.reindex([(line, window_name) for line in ROUTES for window_name in WINDOWS])
    wide.columns = [f"{indicator} ({day_name[:3]})" for indicator, day_name in wide.columns]
    tex(wide.reset_index(), "t3_routes", "ll" + "r" * 8, digits={column: 3 if column.startswith("η") else 1 for column in wide.columns})
    tex(pd.DataFrame(day_rows).query("день == 'будни'").drop(columns="день"), "t3_plan", "lp{5.6cm}rrr", digits=3)

    # рисунок: интервалы в течение суток против планового интервала из frequencies.txt
    schedule, _ = sched()
    ref = ref_stops(schedule)
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.1), sharey=False)
    for ax, line in zip(axes, HEADWAY_EXAMPLES):
        events = schedule.at(line, ref[line])
        departures, plan = events.dep.values, schedule.trips.plan.reindex(events.trip_id).values
        ax.plot(departures[1:] / SECONDS_PER_HOUR, np.diff(departures) / 60, color=BLUE, lw=1.2, drawstyle="steps-pre", label="интервал по расписанию")
        ax.plot(departures[1:] / SECONDS_PER_HOUR, plan[1:] / 60, color=ORANGE, lw=1.2, ls="--", label="план (frequencies.txt)")
        for window_start, window_end in WINDOWS.values():
            ax.axvspan(window_start / SECONDS_PER_HOUR, window_end / SECONDS_PER_HOUR, color="#f0efec", zorder=0)
        ax.set_title(line.split("/")[0], fontsize=8, color=INK, loc="left")
        ax.set_xlabel("время суток, ч")
        ax.set_xlim(5, 25), ax.set_xticks([6, 12, 18, 24])
        ax.set_ylim(0, None)
    axes[0].set_ylabel("интервал, мин")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=2, fontsize=7, bbox_to_anchor=(0.5, 1.08))
    save(fig, "f3_headways")
    arrival_model_table(schedule, ref)


def arrival_model_table(schedule, reference):
    """Сравнение двух моделей на утренних отправлениях семи направлений."""
    rows = []
    for line in ROUTES:
        departures = schedule.at(line, reference[line]).dep.values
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
    schedule, clusters = sched()
    rows = []
    for district, name in STOPS:
        cluster_id = point(schedule, clusters, district, name)
        for wname, (window_start, window_end) in WINDOWS.items():
            summary = net.stop_metrics(schedule, cluster_id, window_start, window_end)
            rows.append({"точка": name.title()[:34], "район": district[:5] + ".", "окно": wname[:4], "направлений": summary["lines"], "целей": summary["targets"],
                         "отпр./ч": summary["dep_h"], "S1, мин": summary["S1"] / 60, "без объед., мин": summary["S1_one"] / 60, "S2": summary["S2"]})
    stop_results = pd.DataFrame(rows)
    tex(stop_results, "t4_stops", "p{5.2cm}llrrrrrr", digits={"отпр./ч": 0, "S1, мин": 1, "без объед., мин": 1, "S2": 2})

    # рисунок: слева «гантели» S1 без объединения -> с объединением (утро), справа — «паровозик» на одной остановке
    am = stop_results[stop_results.окно == "утро"].iloc[::-1]
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(7.2, 3.0), gridspec_kw={"width_ratios": [1.15, 1], "wspace": 0.28})
    positions = np.arange(len(am))
    ax.hlines(positions, am["S1, мин"], am["без объед., мин"], color="#b9b8b2", lw=2, zorder=1)
    ax.scatter(am["без объед., мин"], positions, color=ORANGE, s=22, zorder=2, label="лучший одиночный маршрут")
    ax.scatter(am["S1, мин"], positions, color=BLUE, s=22, zorder=2, label="S1: все попутные вместе")
    for yi, (s1, s2) in enumerate(zip(am["без объед., мин"], am["S2"])):
        ax.text(s1 + 0.35, yi, f"S2 = {s2:.2f}".replace(".", ","), va="center", fontsize=7, color=INK)
    ax.set_yticks(positions, [f"{stop_name[:26]} ({district_name})" for stop_name, district_name in zip(am.точка, am.район)], fontsize=7, color=INK)
    ax.set_xlabel("среднее ожидание до цели, мин (утро 07–10)")
    ax.set_xlim(0, am["без объед., мин"].max() + 5)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower left", bbox_to_anchor=(-0.02, 1.0), ncol=2, fontsize=7, handletextpad=0.2, columnspacing=1)
    cluster_id = point(schedule, clusters, "Колпинский", "МЕТАЛЛОСТРОЙ, ПЕТРОЗАВОДСКОЕ ШОССЕ, УГОЛ ЦЕНТРАЛЬНОЙ УЛ.")
    by = net.stop_metrics(schedule, cluster_id, *AM)["by_target"]
    target = by[by.eta == by.eta.min()].index[0]
    journeys = net.direct(schedule, ids(schedule, cluster_id), ids(schedule, target))
    journeys = journeys[(journeys.dep >= 7 * SECONDS_PER_HOUR) & (journeys.dep < 8.5 * SECONDS_PER_HOUR)]
    order = list(journeys.line.value_counts().index)
    for line_index, line in enumerate(order):
        bx.vlines(journeys.dep[journeys.line == line] / SECONDS_PER_HOUR, line_index - 0.32, line_index + 0.32, color=BLUE, lw=1.4)
    bx.vlines(journeys.dep / SECONDS_PER_HOUR, len(order) - 0.32, len(order) + 0.32, color=INK, lw=1.0)
    bx.set_yticks(range(len(order) + 1), [line_name.split("/")[0] for line_name in order] + ["все вместе"], fontsize=7, color=INK)
    bx.set_xlabel("время отправления, ч")
    bx.set_title(f"Металлострой → {clusters.name[target].title().strip()[:24]}: η = {by.eta.min():.2f}".replace(".", ","), fontsize=8, color=INK, loc="left")
    print(f"рисунок f4: {len(journeys)} рейсов {journeys.line.nunique()} направлений с 7:00 до 8:30 до цели «{clusters.name[target]}»")
    bx.grid(axis="y", visible=False)
    save(fig, "f4_stops")
