"""Задание 5. Поездки по расписанию и согласованность пересадок."""
from __future__ import annotations

import numpy as np
import pandas as pd
from gtfs.analysis import metrics
from gtfs.analysis import net

from gtfs.config import TABLE_DIR, SECONDS_PER_HOUR, AM, JCAP
from gtfs.output import INK, BLUE, ORANGE, plt, save_table, save
from gtfs.schedule import sched, point, ids


# ================================================================ задание 5
PAIRS = [
    (("Колпинский", "УЛ. ВАВИЛОВА"), ("", 'СТ. МЕТРО "КУПЧИНО"')),
    (("Колпинский", "ПР. ЛЕНИНА, 53"), ("Колпинский", "МЕТАЛЛОСТРОЙ, ПЕТРОЗАВОДСКОЕ ШОССЕ, УГОЛ ЦЕНТРАЛЬНОЙ УЛ.")),
    (("Приморский", 'СТ. МЕТРО "БЕГОВАЯ"'), ("Петроградский", 'СТ. МЕТРО "ПЕТРОГРАДСКАЯ"')),
    (("Приморский", 'СТ. МЕТРО "ПИОНЕРСКАЯ"'), ("Петроградский", 'СТ. МЕТРО "ПЕТРОГРАДСКАЯ"')),
    (("Приморский", 'СТ. МЕТРО "КОМЕНДАНТСКИЙ ПРОСПЕКТ"'), ("Петроградский", 'СТ. МЕТРО "ГОРЬКОВСКАЯ"')),
    (("Приморский", 'СТ. МЕТРО "ЧЁРНАЯ РЕЧКА"'), ("Петроградский", 'СТ. МЕТРО "КРЕСТОВСКИЙ ОСТРОВ"')),
]
JOURNEY_EXAMPLES = (1, 2)
SLACKS = [180, 300, 420]


def short(name):
    if name.startswith("МЕТАЛЛОСТРОЙ, "):
        return "Металлострой, Центральная ул."
    return name.replace("СТ. МЕТРО ", "м. ").title().replace('"', "").replace("М. ", "м. ")


def better_share(direct_options, transfer_options, window_start, window_end, step=30.0):
    """Доля моментов выхода в окне, когда вариант с пересадкой привозит строго раньше прямого."""
    passenger_times = np.arange(window_start, window_end, step)
    def arrive(options):
        dep, arr, _ = metrics.pareto(options.dep, options.arr)
        return np.r_[arr, np.inf][np.searchsorted(dep, passenger_times)]
    return float((arrive(transfer_options) < arrive(direct_options)).mean())


def task5():
    schedule, clusters = sched()
    walk = net.walk_table(schedule)
    window_start, window_end = AM
    rows, links, sens, keep = [], [], [], {}
    lines, route_edges = net.route_graph(schedule)
    line_index = pd.Series(np.arange(len(lines)), index=lines)
    line_stops = net.line_stops(schedule)
    limits = line_stops.groupby("line").seq.agg(["min", "max"])
    line_stops = line_stops.join(limits, on="line")
    for pa, pb in PAIRS:
        label = f"{short(pa[1])} → {short(pb[1])}"
        origin_stops, destination_stops = ids(schedule, point(schedule, clusters, *pa)), ids(schedule, point(schedule, clusters, *pb))
        direct_options = net.direct(schedule, origin_stops, destination_stops)
        direct_lines = set(direct_options.line)
        ej_d = metrics.mean_time(direct_options.dep, direct_options.arr, window_start, window_end, JCAP) / 60 if len(direct_options) else np.nan
        for slack in sorted(SLACKS, key=lambda slack_seconds: slack_seconds != 300):             # сначала 5 мин: по нему фиксируется главная связка
            transfer_options = net.one_transfer(schedule, origin_stops, destination_stops, slack, walk, skip_lines=direct_lines)
            ej_t = metrics.mean_time(transfer_options.dep, transfer_options.arr, window_start, window_end, JCAP) / 60
            best = metrics.mean_time(np.r_[direct_options.dep, transfer_options.dep], np.r_[direct_options.arr, transfer_options.arr], window_start, window_end, JCAP) / 60
            # главный вариант пересадки (самая частая связка маршрутов и остановок) и его согласованность
            if slack == 300:               # главная связка: пара маршрутов, которой пользуется наибольшая доля пассажиров окна
                board = line_stops.loc[line_stops.stop_id.isin(origin_stops) & (line_stops.seq < line_stops["max"]), "line"].unique()
                alight = line_stops.loc[line_stops.stop_id.isin(destination_stops) & (line_stops.seq > line_stops["min"]), "line"].unique()
                edges = route_edges[line_index[board].to_numpy()][:, line_index[alight].to_numpy()].nnz
                if not edges or transfer_options.empty:
                    raise ValueError(f"{label}: у выбранной пары нет связи в графе или стыка по расписанию")
                print(f"{label}: допустимых пар направлений по графу {edges}")
                _, seg, chosen_indices = metrics.saw(transfer_options.dep.values, transfer_options.arr.values, window_start, window_end)
                used = transfer_options.iloc[chosen_indices[chosen_indices >= 0]].assign(share=seg[chosen_indices >= 0])
                shares = used.groupby(["line", "line2"]).share.sum()
                l1, l2 = shares.idxmax()
                via, transfer_boarding_stop = used[(used.line == l1) & (used.line2 == l2)].groupby(["via", "to_node"]).share.sum().idxmax()
                main_share = shares.max() / used.share.sum()
                n_links = len(shares)
                leg1, leg2 = net.direct(schedule, origin_stops, {via}), net.direct(schedule, {transfer_boarding_stop}, destination_stops)
                leg1, leg2 = leg1[leg1.line == l1], leg2[leg2.line == l2]
                walking_time = float(walk[(walk.from_node == via) & (walk.to_node == transfer_boarding_stop)].walk_seconds.iloc[0])
            gap = walking_time + slack
            sigma = metrics.sync_index(leg1.dep, leg1.arr, leg2.dep, leg2.arr, gap, window_start, window_end)
            sens.append({"пара": label, "запас, мин": slack // 60, "EJ с пересадкой, мин": ej_t, "EJ лучшего из двух, мин": best,
                         "пересадка быстрее, % времени": 100 * better_share(direct_options, transfer_options, window_start, window_end) if len(direct_options) else np.nan,
                         "ожидание на пересадке, мин": metrics.mean_over_passengers(transfer_options.dep, transfer_options.arr, transfer_options.wait, window_start, window_end) / 60, "σ главной связки": sigma})
            if slack == 300:
                keep[label] = (direct_options, transfer_options)
                # Разрешаем пересесть и на направление, которым из начальной точки можно ехать прямо.
                all_transfers = net.one_transfer(schedule, origin_stops, destination_stops, slack, walk) if direct_lines else transfer_options
                unrestricted_time = metrics.mean_time(all_transfers.dep, all_transfers.arr, window_start, window_end, JCAP) / 60
                fin, _ = metrics.connect(leg1.dep, leg1.arr, leg2.dep, leg2.arr, gap)
                ride1 = metrics.mean_over_passengers(leg1.dep, fin, leg1.arr.values - leg1.dep.values, window_start, window_end)
                ride2 = (leg2.arr - leg2.dep)[(leg2.dep >= window_start + ride1 + gap) & (leg2.dep < window_end + ride1 + gap)].mean()
                naive = metrics.mean_wait(leg1.dep, window_start, window_end) + ride1 + gap + metrics.mean_wait(leg2.dep, window_start + ride1 + gap, window_end + ride1 + gap) + ride2
                rows.append({"пара": label, "прямых рейсов/ч": ((direct_options.dep >= window_start) & (direct_options.dep < window_end)).sum() / 3, "EJ прямо": ej_d, "EJ с пересадкой": ej_t, "EJ без запрета": unrestricted_time,
                             "EJ лучшего из двух": best, "J90 лучшего": metrics.quantile_time(np.r_[direct_options.dep, transfer_options.dep], np.r_[direct_options.arr, transfer_options.arr], window_start, window_end, 0.9, JCAP) / 60,
                             "пересадка быстрее, % времени": sens[-1]["пересадка быстрее, % времени"]})
                links.append({"пара": label, "связок": n_links, "главная связка": f"{l1.split('/')[0]} → {l2.split('/')[0]}, {schedule.stops.name[via].title()[:24]}",
                              "её доля, %": 100 * main_share, "сумма средних": naive / 60, "факт": metrics.mean_time(leg1.dep, fin, window_start, window_end, JCAP) / 60, "σ": sigma})
    save_table(pd.DataFrame(rows), "t5_pairs")
    save_table(pd.DataFrame(links), "t5_links")
    sens = pd.DataFrame(sens)
    sens.to_csv(TABLE_DIR / "t5_slack_long.csv", index=False)
    wide = sens.pivot(index="пара", columns="запас, мин", values=["EJ с пересадкой, мин", "пересадка быстрее, % времени", "σ главной связки"]).loc[list(keep)]
    wide.columns = [f"{ {'EJ с пересадкой, мин': 'EJ', 'пересадка быстрее, % времени': 'быстрее, %', 'σ главной связки': 'σ'}[indicator]} ({mm})" for indicator, mm in wide.columns]
    save_table(wide.reset_index(), "t5_slack")

    # рисунок: время в пути в зависимости от момента выхода, по часам суток
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.5))
    hours = np.arange(6, 23)
    for ax, label in zip(axes, [list(keep)[example_index] for example_index in JOURNEY_EXAMPLES]):
        direct_options, transfer_options = keep[label]
        passenger_times = np.arange(6 * SECONDS_PER_HOUR, 23 * SECONDS_PER_HOUR, 60.0)
        dep, arr, _ = metrics.pareto(transfer_options.dep, transfer_options.arr)
        ax.plot(passenger_times / SECONDS_PER_HOUR, (np.r_[arr, np.nan][np.searchsorted(dep, passenger_times)] - passenger_times) / 60, color="#99978e", lw=0.7, zorder=1, label="С пересадкой, при выходе в эту минуту")
        options = [(transfer_options, BLUE, "с пересадкой")]
        if not direct_options.empty:
            options = [(direct_options, ORANGE, "прямой маршрут"), *options, (pd.concat([direct_options, transfer_options]), INK, "лучший из двух")]
        for options, col, lab in options:
            hourly_means = [metrics.mean_time(options.dep, options.arr, hour * SECONDS_PER_HOUR, (hour + 1) * SECONDS_PER_HOUR, JCAP) / 60 for hour in hours]
            ax.plot(np.r_[hours, 23], np.r_[hourly_means, hourly_means[-1]], color=col, drawstyle="steps-post", lw=1.0 if col == INK else 1.6, ls=":" if col == INK else "-", label=lab + " (среднее за час)")
        ax.set_title(label, fontsize=8, color=INK, loc="left")
        ax.set_xlabel("момент выхода на остановку, ч")
        ax.set_xlim(6, 23), ax.set_xticks([6, 9, 12, 15, 18, 21])
        ax.set_ylim(bottom=0)
    axes[0].set_ylabel("время до прибытия, мин")
    fig.suptitle("Сколько займёт поездка при разном времени выхода", fontsize=13, fontweight="bold")
    fig.subplots_adjust(top=.68, bottom=.19, wspace=.23)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=2, fontsize=8, bbox_to_anchor=(.5,.92))
    fig.text(.06,.015,"Вниз по серой линии — до того же отправления осталось меньше ждать. Скачок вверх — прежний рейс уже ушёл.", fontsize=8)
    save(fig, "f5_journeys")
