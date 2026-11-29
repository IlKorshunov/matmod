"""Задание 2. Графы, связность и число пересадок."""
from __future__ import annotations

import copy
import networkx as nx
import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra, shortest_path
from gtfs.analysis import net

from gtfs.paths import RES
from gtfs.experiments.config import DISTRICT_NAMES
from gtfs.experiments.output import INK, BLUE, ORANGE, AQUA, plt, tex, save
from gtfs.experiments.schedule import sched, point, own_lines


# ================================================================ задание 2
def task2():
    S, C = sched()
    own_c = C.index[C.district != ""].values
    G = net.stop_graph(S)
    g_own = G[G.u.isin(own_c) & G.v.isin(own_c)]
    lines, L = net.route_graph(S)
    home = own_lines(S)
    idx = pd.Series(np.arange(len(lines)), lines)[home.index].values
    Lo = L[idx][:, idx]
    D = shortest_path(Lo, unweighted=True)

    # размеры графов и чувствительность к пешеходному расстоянию
    rows = []
    for r in [0, 150, 300, 500]:
        Lr = L if r == net.R_WALK else net.route_graph(S, r)[1]
        own_graph = Lo if r == net.R_WALK else Lr[idx][:, idx]
        Dr = D if r == net.R_WALK else shortest_path(own_graph, unweighted=True)
        ok = np.isfinite(Dr) & (Dr > 0)
        rows.append({"пешком, м": r, "дуг (город)": Lr.nnz, "дуг (районы)": own_graph.nnz,
                     "ср. расстояние": Dr[ok].mean(), "диаметр": int(Dr[ok].max()), "несвязных пар, %": 100 * (~np.isfinite(Dr)).mean()})
    tex(pd.DataFrame(rows), "t2_walk", "rrrrrr", digits={"несвязных пар, %": 1})
    sizes = pd.DataFrame([
        {"граф": "остановок, весь город", "вершин": C.shape[0], "дуг": len(G)},
        {"граф": "остановок, свои районы", "вершин": len(set(g_own.u) | set(g_own.v)), "дуг": len(g_own)},
        {"граф": "маршрутов, весь город", "вершин": len(lines), "дуг": L.nnz},
        {"граф": "маршрутов, свои районы", "вершин": len(idx), "дуг": Lo.nnz}])
    tex(sizes, "t2_sizes", "lrr")
    print("точек по районам:", C.district.value_counts().to_dict(), "| stop_id на точку:", round(C.n_ids.mean(), 2),
          "| направлений по районам:", home.value_counts().to_dict())

    # характеристика 1: точное число пересадок между точками районов
    R = net.rides(S, own_c)
    d_src, d_all = C.district[own_c].values, C.district.values
    names = DISTRICT_NAMES
    tr = pd.DataFrame([{"из / в": a, **{b: (lambda x: x[np.isfinite(x) & (x > 0)].mean() - 1)(R[d_src == a][:, d_all == b]) for b in names},
                        "весь город": (lambda x: x[np.isfinite(x) & (x > 0)].mean() - 1)(R[d_src == a])} for a in names])
    tex(tr, "t2_transfers", "lrrrr")
    kc = R[d_src == "Колпинский"][:, np.isin(d_all, names[:2])]
    reachable = kc[np.isfinite(kc) & (kc > 0)]
    print("Колпинский → Приморский и Петроградский, число пересадок (% достижимых пар):",
          (pd.Series(reachable.astype(int) - 1).value_counts(normalize=True).sort_index() * 100).round(1).to_dict())

    # граф маршрутов занижает число пересадок: он не знает порядка остановок
    sub = copy.copy(S)
    sub.ev = S.ev[S.ev.c.isin(own_c)]
    R0 = net.rides(sub, own_c)[:, own_c]
    ls = net.line_stops(sub)
    edge = ls.groupby("line").seq.agg(["min", "max"]).reindex(ls.line)
    sub_lines, L_sub = net.route_graph(sub)
    li, ci = pd.Series(np.arange(len(sub_lines)), sub_lines), pd.Series(np.arange(len(own_c)), own_c)
    Ds = shortest_path(L_sub, unweighted=True)
    inc = lambda mask: coo_matrix((np.ones(mask.sum()), (ci[ls.c[mask]].values, li[ls.line[mask]].values)), shape=(len(own_c), len(sub_lines))).toarray() > 0
    board, alight = inc(ls.seq.values < edge["max"].values), inc(ls.seq.values > edge["min"].values)
    via = np.stack([Ds[b].min(axis=0) if b.any() else np.full(len(sub_lines), np.inf) for b in board])  # до каждого направления
    est = np.stack([via[:, a].min(axis=1) if a.any() else np.full(len(own_c), np.inf) for a in alight], axis=1)
    both = np.isfinite(R0) & (R0 > 0) & np.isfinite(est)
    print(f"своя подсеть: точное среднее число пересадок {R0[both].mean() - 1:.3f}, по графу маршрутов {est[both].mean():.3f}; "
          f"граф маршрутов занижает в {100 * (est[both] < R0[both] - 1).mean():.1f}% пар, завышает в {100 * (est[both] > R0[both] - 1).mean():.1f}%")

    # характеристика 2: узловые маршруты и остановки
    Gr = nx.from_scipy_sparse_array(Lo, create_using=nx.DiGraph)
    bc = pd.Series(nx.betweenness_centrality(Gr)).sort_index().values
    hubs = pd.DataFrame({"направление": home.index, "район": home.values, "степень": np.asarray(Lo.sum(1)).ravel().astype(int), "посредничество": bc})
    tex(hubs.sort_values("посредничество", ascending=False).head(8), "t2_hub_lines", "llrr", digits=3)
    Gs = nx.from_pandas_edgelist(g_own, "u", "v", ["sec"], create_using=nx.DiGraph)
    bs = pd.Series(nx.betweenness_centrality(Gs, weight="sec")).sort_values(ascending=False).head(8)
    tex(pd.DataFrame({"точка": C.name[bs.index].values, "район": C.district[bs.index].values,
                      "маршрутов": [S.ev[S.ev.c == c].line.str.split("/").str[0].nunique() for c in bs.index], "посредничество": bs.values}),
        "t2_hub_stops", "p{7cm}lrr", digits=3)
    print("компоненты графа остановок своих районов:", sorted(len(c) for c in nx.weakly_connected_components(Gs)))

    # характеристика 3: что изменится, если удалить один маршрут (своя подсеть, точные пересадки)
    base = (R0[np.isfinite(R0) & (R0 > 0)].mean() - 1, int((~np.isfinite(R0)).sum()))
    rows = []
    for route in sorted(set(home.index.str.split("/").str[0])):
        cut = copy.copy(S)
        cut.ev = sub.ev[sub.ev.line.str.split("/").str[0] != route]
        Rc = net.rides(cut, own_c)[:, own_c]
        ok = np.isfinite(Rc) & (Rc > 0)
        rows.append({"маршрут": route, "район": home[home.index.str.split("/").str[0] == route].iloc[0],
                     "пар без связи": int((~np.isfinite(Rc)).sum()) - base[1],
                     "рост числа пересадок": (Rc[ok].mean() - 1) - (R0[ok].mean() - 1)})
    rem = pd.DataFrame(rows)
    rem.to_csv(RES / "t2_removal_full.csv", index=False)
    tex(pd.concat([rem.sort_values("пар без связи", ascending=False).head(4),
                   rem[rem["пар без связи"] == 0].sort_values("рост числа пересадок", ascending=False).head(4)]),
        "t2_removal", "llrr", digits=4)
    print(f"своя подсеть: среднее число пересадок {base[0]:.3f}, недостижимых упорядоченных пар {base[1]} из {R0.size}; "
          f"маршрутов, удаление которых ничего не меняет: {((rem.iloc[:, 2] == 0) & (rem.iloc[:, 3].abs() < 1e-4)).sum()} из {len(rem)}")

    # характеристика 4: связность районов с центром (Гостиный двор): пересадки и время в салоне
    centre = point(S, C, "", 'СТ. МЕТРО "ГОСТИНЫЙ ДВОР"')
    w = net.walk_table(S)
    w = w[w.w > 0].assign(u=lambda t: S.stops.c.reindex(t.u).values, v=lambda t: S.stops.c.reindex(t.v).values)
    w = w[w.u != w.v].groupby(["u", "v"]).w.min().reset_index()
    n = len(C)
    M = coo_matrix((np.r_[G.sec, w.w + 1], (np.r_[G.u, w.u], np.r_[G.v, w.v])), shape=(n, n)).tocsr()
    tt = dijkstra(M.T, indices=centre) / 60                           # до центра: граф с обращёнными дугами
    Rc = R[:, centre] - 1
    conn = pd.DataFrame({"район": names,
                         "пересадок, медиана": [int(np.median(Rc[d_src == a])) for a in names],
                         "точек с ≤ 1 пересадкой, %": [100 * (Rc[d_src == a] <= 1).mean() for a in names],
                         "без ожидания, мин": [np.median(tt[own_c][d_src == a]) for a in names]})
    tex(conn, "t2_centre", "lrrr", digits=0)

    # рисунок графа маршрутов своих районов: положение вершины — центр масс остановок направления в своих районах
    ls_all = net.line_stops(S).merge(S.stops[["lat", "lon", "district"]], left_on="stop_id", right_index=True)
    pos = ls_all[ls_all.district != ""].groupby("line")[["lon", "lat"]].mean().reindex(home.index)
    kind = home.index.str.extract(r"^(Тб|Тм|А)")[0].values
    deg = np.asarray(Lo.sum(1)).ravel()
    ii, jj = Lo.nonzero()
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.3))
    for ax, (title, sel) in zip(axes, [("Приморский и Петроградский", home.values != "Колпинский"),
                                     ("Колпинский", home.values == "Колпинский")]):
        e = sel[ii] & sel[jj]
        ax.plot(np.c_[pos.lon.values[ii[e]], pos.lon.values[jj[e]]].T, np.c_[pos.lat.values[ii[e]], pos.lat.values[jj[e]]].T, color="#b9b8b2", lw=0.2, alpha=0.25, zorder=1)
        for k, col, lab in [("А", BLUE, "автобус"), ("Тб", ORANGE, "троллейбус"), ("Тм", AQUA, "трамвай")]:
            s = sel & (kind == k)
            ax.scatter(pos.lon[s], pos.lat[s], s=4 + deg[s] * 0.5, color=col, edgecolor="white", linewidth=0.5, zorder=2, label=lab)
        top = pd.Series(bc * sel, home.index.str.split("/").str[0]).groupby(level=0).max().nlargest(3)
        for k, (route, _) in enumerate(top.items()):                 # подписи: три маршрута с наибольшим посредничеством
            i = int(np.flatnonzero(sel & (home.index.str.split("/").str[0] == route))[0])
            ax.annotate(route, (pos.lon.iloc[i], pos.lat.iloc[i]), xytext=(18, 14 - 16 * k), textcoords="offset points", fontsize=7, color=INK,
                        arrowprops={"arrowstyle": "-", "color": INK, "lw": 0.6}, bbox={"fc": "white", "ec": "none", "pad": 1})
        print(f"рисунок: {title}: {sel.sum()} направлений, {int(e.sum())} дуг внутри, {int((sel[ii] & ~sel[jj]).sum())} дуг в другую часть")
        ax.set_title(f"{title}: {sel.sum()}", fontsize=8, color=INK, loc="left")
        ax.set_aspect(1 / np.cos(np.deg2rad(59.9)), adjustable="datalim")
        ax.grid(False)
        ax.set_xticks([]), ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(False)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=3, fontsize=7, markerscale=0.8)
    save(fig, "f2_route_graph")
