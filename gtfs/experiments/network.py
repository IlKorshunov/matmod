"""Задание 2. Графы, связность и число пересадок."""
from __future__ import annotations

import copy
import networkx as nx
import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra, shortest_path
from gtfs.analysis import net

from gtfs.config import RES, DISTRICT_NAMES
from gtfs.presentation.output import INK, BLUE, ORANGE, AQUA, plt, tex, save
from gtfs.schedule import sched, point, own_lines


# ================================================================ задание 2
def task2():
    schedule, clusters = sched()
    own_c = clusters.index[clusters.district != ""].values
    stop_edges = net.stop_graph(schedule)
    g_own = stop_edges[stop_edges.from_node.isin(own_c) & stop_edges.to_node.isin(own_c)]
    lines, route_edges = net.route_graph(schedule)
    home = own_lines(schedule)
    idx = pd.Series(np.arange(len(lines)), lines)[home.index].values
    Lo = route_edges[idx][:, idx]
    route_distances = shortest_path(Lo, unweighted=True)

    # размеры графов и чувствительность к пешеходному расстоянию
    rows = []
    for radius_m in [0, 150, 300, 500]:
        Lr = route_edges if radius_m == net.R_WALK else net.route_graph(schedule, radius_m)[1]
        own_graph = Lo if radius_m == net.R_WALK else Lr[idx][:, idx]
        Dr = route_distances if radius_m == net.R_WALK else shortest_path(own_graph, unweighted=True)
        ok = np.isfinite(Dr) & (Dr > 0)
        rows.append({"пешком, м": radius_m, "дуг (город)": Lr.nnz, "дуг (районы)": own_graph.nnz,
                     "ср. расстояние": Dr[ok].mean(), "диаметр": int(Dr[ok].max()), "несвязных пар, %": 100 * (~np.isfinite(Dr)).mean()})
    tex(pd.DataFrame(rows), "t2_walk", "rrrrrr", digits={"несвязных пар, %": 1})
    sizes = pd.DataFrame([
        {"граф": "остановок, весь город", "вершин": clusters.shape[0], "дуг": len(stop_edges)},
        {"граф": "остановок, свои районы", "вершин": len(set(g_own.from_node) | set(g_own.to_node)), "дуг": len(g_own)},
        {"граф": "маршрутов, весь город", "вершин": len(lines), "дуг": route_edges.nnz},
        {"граф": "маршрутов, свои районы", "вершин": len(idx), "дуг": Lo.nnz}])
    tex(sizes, "t2_sizes", "lrr")
    print("точек по районам:", clusters.district.value_counts().to_dict(), "| stop_id на точку:", round(clusters.n_ids.mean(), 2),
          "| направлений по районам:", home.value_counts().to_dict())

    # характеристика 1: точное число пересадок между точками районов
    ride_counts = net.rides(schedule, own_c)
    d_src, d_all = clusters.district[own_c].values, clusters.district.values
    names = DISTRICT_NAMES
    def mean_transfers(counts):
        reachable = counts[np.isfinite(counts) & (counts > 0)]
        return reachable.mean() - 1

    district_rows = []
    for origin_district in names:
        from_district = ride_counts[d_src == origin_district]
        row = {"из / в": origin_district}
        for destination_district in names: row[destination_district] = mean_transfers(from_district[:, d_all == destination_district])
        row["весь город"] = mean_transfers(from_district)
        district_rows.append(row)
    tex(pd.DataFrame(district_rows), "t2_transfers", "lrrrr")
    kc = ride_counts[d_src == "Колпинский"][:, np.isin(d_all, names[:2])]
    reachable = kc[np.isfinite(kc) & (kc > 0)]
    print("Колпинский → Приморский и Петроградский, число пересадок (% достижимых пар):",
          (pd.Series(reachable.astype(int) - 1).value_counts(normalize=True).sort_index() * 100).round(1).to_dict())

    # граф маршрутов занижает число пересадок: он не знает порядка остановок
    sub = copy.copy(schedule)
    sub.ev = schedule.ev[schedule.ev.cluster_id.isin(own_c)]
    R0 = net.rides(sub, own_c)[:, own_c]
    ls = net.line_stops(sub)
    edge = ls.groupby("line").seq.agg(["min", "max"]).reindex(ls.line)
    sub_lines, L_sub = net.route_graph(sub)
    li, ci = pd.Series(np.arange(len(sub_lines)), sub_lines), pd.Series(np.arange(len(own_c)), own_c)
    Ds = shortest_path(L_sub, unweighted=True)
    inc = lambda mask: coo_matrix((np.ones(mask.sum()), (ci[ls.cluster_id[mask]].values, li[ls.line[mask]].values)), shape=(len(own_c), len(sub_lines))).toarray() > 0
    board, alight = inc(ls.seq.values < edge["max"].values), inc(ls.seq.values > edge["min"].values)
    via = np.stack([Ds[boarding_mask].min(axis=0) if boarding_mask.any() else np.full(len(sub_lines), np.inf) for boarding_mask in board])  # до каждого направления
    est = np.stack([via[:, alighting_mask].min(axis=1) if alighting_mask.any() else np.full(len(own_c), np.inf) for alighting_mask in alight], axis=1)
    both = np.isfinite(R0) & (R0 > 0) & np.isfinite(est)
    print(f"своя подсеть: точное среднее число пересадок {R0[both].mean() - 1:.3f}, по графу маршрутов {est[both].mean():.3f}; "
          f"граф маршрутов занижает в {100 * (est[both] < R0[both] - 1).mean():.1f}% пар, завышает в {100 * (est[both] > R0[both] - 1).mean():.1f}%")

    # характеристика 2: узловые маршруты и остановки
    Gr = nx.from_scipy_sparse_array(Lo, create_using=nx.DiGraph)
    bc = pd.Series(nx.betweenness_centrality(Gr)).sort_index().values
    hubs = pd.DataFrame({"направление": home.index, "район": home.values, "степень": np.asarray(Lo.sum(1)).ravel().astype(int), "посредничество": bc})
    tex(hubs.sort_values("посредничество", ascending=False).head(8), "t2_hub_lines", "llrr", digits=3)
    Gs = nx.from_pandas_edgelist(g_own, "from_node", "to_node", ["sec"], create_using=nx.DiGraph)
    bs = pd.Series(nx.betweenness_centrality(Gs, weight="sec")).sort_values(ascending=False).head(8)
    tex(pd.DataFrame({"точка": clusters.name[bs.index].values, "район": clusters.district[bs.index].values,
                      "маршрутов": [schedule.ev[schedule.ev.cluster_id == cluster_id].line.str.split("/").str[0].nunique() for cluster_id in bs.index], "посредничество": bs.values}),
        "t2_hub_stops", "p{7cm}lrr", digits=3)
    print("компоненты графа остановок своих районов:", sorted(len(component) for component in nx.weakly_connected_components(Gs)))

    # характеристика 3: что изменится, если удалить один маршрут (своя подсеть, точные пересадки)
    base = (R0[np.isfinite(R0) & (R0 > 0)].mean() - 1, int((~np.isfinite(R0)).sum()))
    rows = []
    for route in sorted(set(home.index.str.split("/").str[0])):
        cut = copy.copy(schedule)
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
    centre = point(schedule, clusters, "", 'СТ. МЕТРО "ГОСТИНЫЙ ДВОР"')
    walk_edges = net.walk_table(schedule)
    walk_edges = walk_edges[walk_edges.walk_seconds > 0].assign(from_node=lambda edges: schedule.stops.cluster_id.reindex(edges.from_node).values, to_node=lambda edges: schedule.stops.cluster_id.reindex(edges.to_node).values)
    walk_edges = walk_edges[walk_edges.from_node != walk_edges.to_node].groupby(["from_node", "to_node"]).walk_seconds.min().reset_index()
    cluster_count = len(clusters)
    travel_times = coo_matrix((np.r_[stop_edges.sec, walk_edges.walk_seconds + 1], (np.r_[stop_edges.from_node, walk_edges.from_node], np.r_[stop_edges.to_node, walk_edges.to_node])), shape=(cluster_count, cluster_count)).tocsr()
    tt = dijkstra(travel_times.T, indices=centre) / 60                           # до центра: граф с обращёнными дугами
    Rc = ride_counts[:, centre] - 1
    conn = pd.DataFrame({"район": names,
                         "пересадок, медиана": [int(np.median(Rc[d_src == origin_district])) for origin_district in names],
                         "точек с ≤ 1 пересадкой, %": [100 * (Rc[d_src == origin_district] <= 1).mean() for origin_district in names],
                         "без ожидания, мин": [np.median(tt[own_c][d_src == origin_district]) for origin_district in names]})
    tex(conn, "t2_centre", "lrrr", digits=0)

    # рисунок графа маршрутов своих районов: положение вершины — центр масс остановок направления в своих районах
    ls_all = net.line_stops(schedule).merge(schedule.stops[["lat", "lon", "district"]], left_on="stop_id", right_index=True)
    pos = ls_all[ls_all.district != ""].groupby("line")[["lon", "lat"]].mean().reindex(home.index)
    kind = home.index.str.extract(r"^(Тб|Тм|А)")[0].values
    deg = np.asarray(Lo.sum(1)).ravel()
    ii, jj = Lo.nonzero()
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.3))
    for ax, (title, sel) in zip(axes, [("Приморский и Петроградский", home.values != "Колпинский"),
                                     ("Колпинский", home.values == "Колпинский")]):
        visible_edges = sel[ii] & sel[jj]
        ax.plot(np.c_[pos.lon.values[ii[visible_edges]], pos.lon.values[jj[visible_edges]]].T, np.c_[pos.lat.values[ii[visible_edges]], pos.lat.values[jj[visible_edges]]].T, color="#b9b8b2", lw=0.2, alpha=0.25, zorder=1)
        for mode, col, lab in [("А", BLUE, "автобус"), ("Тб", ORANGE, "троллейбус"), ("Тм", AQUA, "трамвай")]:
            visible_lines = sel & (kind == mode)
            ax.scatter(pos.lon[visible_lines], pos.lat[visible_lines], s=4 + deg[visible_lines] * 0.5, color=col, edgecolor="white", linewidth=0.5, zorder=2, label=lab)
        top = pd.Series(bc * sel, home.index.str.split("/").str[0]).groupby(level=0).max().nlargest(3)
        for label_number, (route, _) in enumerate(top.items()):                 # подписи: три маршрута с наибольшим посредничеством
            label_index = int(np.flatnonzero(sel & (home.index.str.split("/").str[0] == route))[0])
            ax.annotate(route, (pos.lon.iloc[label_index], pos.lat.iloc[label_index]), xytext=(18, 14 - 16 * label_number), textcoords="offset points", fontsize=7, color=INK,
                        arrowprops={"arrowstyle": "-", "color": INK, "lw": 0.6}, bbox={"fc": "white", "ec": "none", "pad": 1})
        print(f"рисунок: {title}: {sel.sum()} направлений, {int(visible_edges.sum())} дуг внутри, {int((sel[ii] & ~sel[jj]).sum())} дуг в другую часть")
        ax.set_title(f"{title}: {sel.sum()}", fontsize=8, color=INK, loc="left")
        ax.set_aspect(1 / np.cos(np.deg2rad(59.9)), adjustable="datalim")
        ax.grid(False)
        ax.set_xticks([]), ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(False)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=3, fontsize=7, markerscale=0.8)
    save(fig, "f2_route_graph")
