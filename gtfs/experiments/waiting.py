"""Задания 3 и 4. Ожидание на маршрутах и остановках."""
from __future__ import annotations

import numpy as np
import pandas as pd
from gtfs.analysis import metrics
from gtfs.analysis import net
from gtfs.boundary_values.examples import synthetic_table
from gtfs.analysis.passenger_models import compare_arrivals

from gtfs.config import TABLE_DIR, WD, WE, SECONDS_PER_HOUR, AM, WINDOWS, ROUTES, HEADWAY_EXAMPLES, STOPS
from gtfs.output import INK, BLUE, ORANGE, plt, save_table, save
from gtfs.schedule import sched, point, ids, ref_stops, route_row


# ================================================================ задание 3
def task3():
    save_table(synthetic_table(), "t3_synthetic")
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
    save_table(wide.reset_index(), "t3_routes")
    save_table(pd.DataFrame(day_rows).query("день == 'будни'").drop(columns="день"), "t3_plan")

    # рисунок: интервалы в течение суток против планового интервала из frequencies.txt
    schedule, _ = sched()
    ref = ref_stops(schedule)
    fig, axes = plt.subplots(1, 3, figsize=(9, 3.2), sharey=False)
    for ax, line in zip(axes, HEADWAY_EXAMPLES):
        events = schedule.at(line, ref[line])
        departures, plan = events.dep.values, schedule.trips.plan.reindex(events.trip_id).values
        ax.plot(departures[1:] / SECONDS_PER_HOUR, np.diff(departures) / 60, color=BLUE, lw=1.2, drawstyle="steps-pre", label="Разница между соседними отправлениями")
        ax.plot(departures[1:] / SECONDS_PER_HOUR, plan[1:] / 60, color=ORANGE, lw=1.2, ls="--", label="Интервал, записанный в frequencies.txt")
        for window_start, window_end in WINDOWS.values():
            ax.axvspan(window_start / SECONDS_PER_HOUR, window_end / SECONDS_PER_HOUR, color="#f0efec", zorder=0)
        stop_name = schedule.stops.at[ref[line], "name"].title().replace('Ст. Метро ', 'м. ')
        ax.set_title(f"{line} · {stop_name}", fontsize=8, color=INK, wrap=True)
        if not np.isfinite(plan[1:]).any(): ax.text(.04,.04,"Плановый интервал не задан", transform=ax.transAxes, fontsize=8, backgroundcolor="white")
        ax.set_xlabel("время суток, ч")
        ax.set_xlim(5, 25), ax.set_xticks([6, 12, 18, 24])
        ax.set_ylim(0, None)
    axes[0].set_ylabel("интервал, мин")
    fig.subplots_adjust(top=.74, bottom=.22, wspace=.34)
    fig.suptitle("Сколько минут проходит между рейсами автобуса", fontweight="bold", fontsize=13)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=2, fontsize=8, bbox_to_anchor=(.5,.92))
    fig.text(.07,.01,"Серый фон — окна исследования, 07:00–10:00 и 12:00–15:00. Чем выше линия, тем дольше перерыв между рейсами.",fontsize=8)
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
    save_table(pd.DataFrame(rows), "t3_arrival_models")


# ================================================================ задание 4
def task4():
    schedule, clusters = sched()
    rows = []
    sensitivity = []
    for district, name in STOPS:
        cluster_id = point(schedule, clusters, district, name)
        for wname, (window_start, window_end) in WINDOWS.items():
            summary = net.stop_metrics(schedule, cluster_id, window_start, window_end)
            if summary["targets"] and (window_start, window_end) == AM:
                targets = summary["by_target"]
                metro = clusters.name.reindex(targets.index).str.contains("СТ. МЕТРО", regex=False, na=False)
                weights = 1 + metro.astype(int)
                regularity = targets.eta.dropna()
                sensitivity.append({"Остановка отправления": name.title(), "Прямых целей": len(targets),
                                    "Целей у метро": int(metro.sum()), "S1 равные веса, мин": summary["S1"] / 60,
                                    "S1 двойной вес метро, мин": np.average(targets.ew, weights=weights) / 60,
                                    "S2 равные веса": summary["S2"],
                                    "S2 двойной вес метро": np.average(regularity, weights=weights.loc[regularity.index]) if len(regularity) else np.nan})
            rows.append({"точка": name.title(), "район": district, "окно": wname, "направлений": summary["lines"], "целей": summary["targets"],
                         "отпр./ч": summary["dep_h"], "S1, мин": summary["S1"] / 60, "без объед., мин": summary["S1_one"] / 60, "S2": summary["S2"]})
    pd.DataFrame(sensitivity).to_csv(TABLE_DIR / "t4_weights.csv", index=False)
    stop_results = pd.DataFrame(rows)
    save_table(stop_results, "t4_stops")

    # рисунок: слева «гантели» S1 без объединения -> с объединением (утро), справа — «паровозик» на одной остановке
    am = stop_results[stop_results.окно.str.startswith("утро")].iloc[::-1]
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(10.4, 3.9), gridspec_kw={"width_ratios": [1, 1], "wspace": 0.38})
    positions = np.arange(len(am))
    ax.hlines(positions, am["S1, мин"], am["без объед., мин"], color="#b9b8b2", lw=2, zorder=1)
    ax.scatter(am["без объед., мин"], positions, color=ORANGE, s=22, zorder=2, label="Ждать один лучший маршрут к каждой цели")
    ax.scatter(am["S1, мин"], positions, color=BLUE, s=22, zorder=2, label="Сесть в первый подходящий (S1)")
    labels = am.точка.str.replace('Ст. Метро "', '', regex=False).str.rstrip('"')
    labels = labels.str.replace("Ул. Веры Слуцкой, Угол Пролетарской Ул.", "Ул. Веры Слуцкой", regex=False)
    labels = labels.str.replace("Металлострой, Петрозаводское Шоссе, Угол Центральной Ул.", "Металлострой, Центральная ул.", regex=False)
    ax.set_yticks(positions, labels, fontsize=8)
    ax.set_xlabel("Среднее ожидание посадки, мин")
    ax.set_xlim(left=0)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper left", bbox_to_anchor=(0, -.17), fontsize=8)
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
    bx.set_xticks([7, 7.5, 8, 8.5], ["07:00", "07:30", "08:00", "08:30"])
    bx.set_xlabel("Время отправления из Металлостроя")
    destination = clusters.name[target].split(", ")[-1].capitalize()
    bx.set_title(f"Металлострой: Центральная ул. → {destination}", fontsize=9, loc="left")
    ax.set_title("Десять точек посадки · 07:00–10:00", fontsize=9, loc="left")
    fig.subplots_adjust(left=.18, right=.97, top=.79, bottom=.32)
    fig.suptitle("Сколько ждать транспорт до нужной остановки", fontsize=13, fontweight="bold")
    bx.text(0,-.28,"Штрих — рейс до этой остановки. Строка «все вместе»\nобъединяет отправления всех показанных направлений.",
            transform=bx.transAxes, fontsize=8, va="top")
    print(f"рисунок f4: {len(journeys)} рейсов {journeys.line.nunique()} направлений с 7:00 до 8:30 до цели «{clusters.name[target]}»")
    bx.grid(axis="y", visible=False)
    save(fig, "f4_stops")
