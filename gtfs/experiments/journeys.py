"""Задание 5. Поездки по расписанию и согласованность пересадок."""
from __future__ import annotations

import numpy as np
import pandas as pd
from gtfs.analysis import metrics as m
from gtfs.analysis import net

from gtfs.paths import RES
from gtfs.experiments.config import H, AM, JCAP
from gtfs.experiments.output import INK, BLUE, ORANGE, plt, tex, save
from gtfs.experiments.schedule import sched, point, ids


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
    return name.replace("СТ. МЕТРО ", "м. ").title().replace('"', "").replace("М. ", "м. ").replace("Технологический Институт", "Технологический ин-т")


def pair_options(S, C, walk, pa, pb, slack):
    A, B = ids(S, point(S, C, *pa)), ids(S, point(S, C, *pb))
    d = net.direct(S, A, B)
    return A, B, d, net.one_transfer(S, A, B, slack, walk, skip_lines=set(d.line))


def better_share(d, j, a, b, step=30.0):
    """Доля моментов выхода в окне, когда вариант с пересадкой привозит строго раньше прямого."""
    t = np.arange(a, b, step)
    def arrive(x):
        dep, arr, _ = m.pareto(x.dep, x.arr)
        return np.r_[arr, np.inf][np.searchsorted(dep, t)]
    return float((arrive(j) < arrive(d)).mean())


def task5():
    S, C = sched()
    walk = net.walk_table(S)
    a, b = AM
    rows, links, sens, keep = [], [], [], {}
    lines, route_edges = net.route_graph(S)
    line_index = pd.Series(np.arange(len(lines)), index=lines)
    line_stops = net.line_stops(S)
    limits = line_stops.groupby("line").seq.agg(["min", "max"])
    line_stops = line_stops.join(limits, on="line")
    for pa, pb in PAIRS:
        label = f"{short(pa[1])} → {short(pb[1])}"
        for slack in sorted(SLACKS, key=lambda x: x != 300):             # сначала 5 мин: по нему фиксируется главная связка
            A, B, d, j = pair_options(S, C, walk, pa, pb, slack)
            ej_d = m.mean_time(d.dep, d.arr, a, b, JCAP) / 60 if len(d) else np.nan
            ej_t = m.mean_time(j.dep, j.arr, a, b, JCAP) / 60
            best = m.mean_time(np.r_[d.dep, j.dep], np.r_[d.arr, j.arr], a, b, JCAP) / 60
            # главный вариант пересадки (самая частая связка маршрутов и остановок) и его согласованность
            if slack == 300:               # главная связка: пара маршрутов, которой пользуется наибольшая доля пассажиров окна
                board = line_stops.loc[line_stops.stop_id.isin(A) & (line_stops.seq < line_stops["max"]), "line"].unique()
                alight = line_stops.loc[line_stops.stop_id.isin(B) & (line_stops.seq > line_stops["min"]), "line"].unique()
                edges = route_edges[line_index[board].to_numpy()][:, line_index[alight].to_numpy()].nnz
                if not edges or j.empty:
                    raise ValueError(f"{label}: у выбранной пары нет связи в графе или стыка по расписанию")
                print(f"{label}: допустимых пар направлений по графу {edges}")
                _, seg, k = m.saw(j.dep.values, j.arr.values, a, b)
                used = j.iloc[k[k >= 0]].assign(share=seg[k >= 0])
                l1, l2 = used.groupby(["line", "line2"]).share.sum().idxmax()
                via, v = used[(used.line == l1) & (used.line2 == l2)].groupby(["via", "v"]).share.sum().idxmax()
                main_share = used.groupby(["line", "line2"]).share.sum().max() / used.share.sum()
                n_links = used.groupby(["line", "line2"]).ngroups
            else:
                l1, l2, via, v = keep[label][:4]
            leg1, leg2 = net.direct(S, A, {via}), net.direct(S, {v}, B)
            leg1, leg2 = leg1[leg1.line == l1], leg2[leg2.line == l2]
            gap = float(walk[(walk.u == via) & (walk.v == v)].w.iloc[0]) + slack
            sigma = m.sync_index(leg1.dep, leg1.arr, leg2.dep, leg2.arr, gap, a, b)
            sens.append({"пара": label, "запас, мин": slack // 60, "EJ с пересадкой, мин": ej_t, "EJ лучшего из двух, мин": best,
                         "пересадка быстрее, % времени": 100 * better_share(d, j, a, b) if len(d) else np.nan,
                         "ожидание на пересадке, мин": m.mean_over_passengers(j.dep, j.arr, j.wait, a, b) / 60, "σ главной связки": sigma})
            if slack == 300:
                keep[label] = (l1, l2, via, v, d, j)
                fin, _ = m.connect(leg1.dep, leg1.arr, leg2.dep, leg2.arr, gap)
                ride1 = m.mean_over_passengers(leg1.dep, fin, leg1.arr.values - leg1.dep.values, a, b)
                ride2 = (leg2.arr - leg2.dep)[(leg2.dep >= a + ride1 + gap) & (leg2.dep < b + ride1 + gap)].mean()
                naive = m.mean_wait(leg1.dep, a, b) + ride1 + gap + m.mean_wait(leg2.dep, a + ride1 + gap, b + ride1 + gap) + ride2
                rows.append({"пара": label, "прямых рейсов/ч": ((d.dep >= a) & (d.dep < b)).sum() / 3, "EJ прямо": ej_d, "EJ с пересадкой": ej_t,
                             "EJ лучшего из двух": best, "J90 лучшего": m.quantile_time(np.r_[d.dep, j.dep], np.r_[d.arr, j.arr], a, b, 0.9, JCAP) / 60,
                             "пересадка быстрее, % времени": sens[-1]["пересадка быстрее, % времени"]})
                links.append({"пара": label, "связок": n_links, "главная связка": f"{l1.split('/')[0]} → {l2.split('/')[0]}, {S.stops.name[via].title()[:24]}",
                              "её доля, %": 100 * main_share, "сумма средних": naive / 60, "факт": m.mean_time(leg1.dep, fin, a, b, JCAP) / 60, "σ": sigma})
    tex(pd.DataFrame(rows), "t5_pairs", "p{6.3cm}rrrrrr", digits={"пересадка быстрее, % времени": 0, "прямых рейсов/ч": 1, "EJ прямо": 1, "EJ с пересадкой": 1, "EJ лучшего из двух": 1, "J90 лучшего": 1})
    tex(pd.DataFrame(links), "t5_links", "p{5.6cm}rp{5.2cm}rrrr", digits={"σ": 2, "её доля, %": 0, "сумма средних": 1, "факт": 1})
    sens = pd.DataFrame(sens)
    sens.to_csv(RES / "t5_slack_long.csv", index=False)
    wide = sens.pivot(index="пара", columns="запас, мин", values=["EJ с пересадкой, мин", "пересадка быстрее, % времени", "σ главной связки"]).loc[list(keep)]
    wide.columns = [f"{ {'EJ с пересадкой, мин': 'EJ', 'пересадка быстрее, % времени': 'быстрее, %', 'σ главной связки': 'σ'}[k]} ({mm})" for k, mm in wide.columns]
    tex(wide.reset_index(), "t5_slack", "p{5.6cm}" + "r" * 9, digits={c: 2 if c.startswith("σ") else 0 if c.startswith("быстрее") else 1 for c in wide.columns})

    # рисунок: время в пути в зависимости от момента выхода, по часам суток
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.6))
    hours = np.arange(6, 23)
    for ax, label in zip(axes, [list(keep)[i] for i in JOURNEY_EXAMPLES]):
        d, j = keep[label][4], keep[label][5]
        t = np.arange(6 * H, 23 * H, 60.0)
        dep, arr, _ = m.pareto(j.dep, j.arr)
        ax.plot(t / H, (np.r_[arr, np.nan][np.searchsorted(dep, t)] - t) / 60, color="#b9b8b2", lw=0.5, zorder=1)
        options = [(j, BLUE, "с пересадкой")]
        if not d.empty:
            options = [(d, ORANGE, "прямой маршрут"), *options, (pd.concat([d, j]), INK, "лучший из двух")]
        for x, col, lab in options:
            y = [m.mean_time(x.dep, x.arr, h * H, (h + 1) * H, JCAP) / 60 for h in hours]
            ax.plot(np.r_[hours, 23], np.r_[y, y[-1]], color=col, drawstyle="steps-post", lw=1.0 if col == INK else 1.6, ls=":" if col == INK else "-", label=lab)
        ax.set_title(label, fontsize=8, color=INK, loc="left")
        ax.set_xlabel("момент выхода на остановку, ч")
        ax.set_xlim(6, 23), ax.set_xticks([6, 9, 12, 15, 18, 21])
        ymax = max(ln.get_ydata()[np.isfinite(ln.get_ydata())].max() for ln in ax.lines[1:])
        ax.set_ylim(0, ymax * 1.15)
    axes[0].set_ylabel("время до прибытия, мин")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=3, fontsize=7, bbox_to_anchor=(0.5, 1.06))
    save(fig, "f5_journeys")
