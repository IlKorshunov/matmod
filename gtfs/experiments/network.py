"""Задание 2. Графы, связность и число пересадок."""
from __future__ import annotations

import copy
import networkx as nx
import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra, shortest_path
from gtfs.analysis import net

from gtfs.config import TABLE_DIR, DISTRICT_NAMES
from gtfs.output import INK, plt, save_table, save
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
    save_table(pd.DataFrame(rows), "t2_walk")
    sizes = pd.DataFrame([
        {"граф": "остановок, весь город", "вершин": clusters.shape[0], "дуг": len(stop_edges)},
        {"граф": "остановок, свои районы", "вершин": len(set(g_own.from_node) | set(g_own.to_node)), "дуг": len(g_own)},
        {"граф": "маршрутов, весь город", "вершин": len(lines), "дуг": route_edges.nnz},
        {"граф": "маршрутов, свои районы", "вершин": len(idx), "дуг": Lo.nnz}])
    save_table(sizes, "t2_sizes")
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
    save_table(pd.DataFrame(district_rows), "t2_transfers")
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
    save_table(hubs.sort_values("посредничество", ascending=False).head(8), "t2_hub_lines")
    Gs = nx.from_pandas_edgelist(g_own, "from_node", "to_node", ["sec"], create_using=nx.DiGraph)
    bs = pd.Series(nx.betweenness_centrality(Gs, weight="sec")).sort_values(ascending=False).head(8)
    save_table(pd.DataFrame({"точка": clusters.name[bs.index].values, "район": clusters.district[bs.index].values,
                      "маршрутов": [schedule.ev[schedule.ev.cluster_id == cluster_id].line.str.split("/").str[0].nunique() for cluster_id in bs.index], "посредничество": bs.values}),
        "t2_hub_stops")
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
    rem.to_csv(TABLE_DIR / "t2_removal_full.csv", index=False)
    save_table(pd.concat([rem.sort_values("пар без связи", ascending=False).head(4),
                   rem[rem["пар без связи"] == 0].sort_values("рост числа пересадок", ascending=False).head(4)]),
        "t2_removal")
    print(f"своя подсеть: среднее число пересадок {base[0]:.3f}, недостижимых упорядоченных пар {base[1]} из {R0.size}; "
          f"маршрутов, удаление которых ничего не меняет: {((rem.iloc[:, 2] == 0) & (rem.iloc[:, 3].abs() < 1e-4)).sum()} из {len(rem)}")

    # характеристика 4: связность районов с центром (Гостиный двор): пересадки и время в салоне
    centre = point(schedule, clusters, "", 'СТ. МЕТРО "ГОСТИНЫЙ ДВОР"')
    walk_edges = net.walk_table(schedule)
    walk_edges = walk_edges[walk_edges.walk_seconds > 0].assign(from_node=lambda edges: schedule.stops.cluster_id.reindex(edges.from_node).values, to_node=lambda edges: schedule.stops.cluster_id.reindex(edges.to_node).values)
    walk_edges = walk_edges[walk_edges.from_node != walk_edges.to_node].groupby(["from_node", "to_node"]).walk_seconds.min().reset_index()
    cluster_count = len(clusters)
    # Если между точками можно и ехать, и идти, пассажир выбирает более быстрый способ.
    edges = pd.concat([stop_edges[["from_node", "to_node", "sec"]], walk_edges.rename(columns={"walk_seconds": "sec"})])
    fastest = edges.groupby(["from_node", "to_node"], as_index=False).sec.min()
    travel_times = coo_matrix((fastest.sec, (fastest.from_node, fastest.to_node)), shape=(cluster_count, cluster_count)).tocsr()
    tt = dijkstra(travel_times.T, indices=centre) / 60                           # до центра: граф с обращёнными дугами
    Rc = ride_counts[:, centre] - 1
    conn = pd.DataFrame({"район": names,
                         "пересадок, медиана": [int(np.median(Rc[d_src == origin_district])) for origin_district in names],
                         "точек с ≤ 1 пересадкой, %": [100 * (Rc[d_src == origin_district] <= 1).mean() for origin_district in names],
                         "без ожидания, мин": [np.median(tt[own_c][d_src == origin_district]) for origin_district in names]})
    save_table(conn, "t2_centre")

    # Матрица показывает каждую направленную дугу; справа те же дуги подсчитаны по районам.
    district_order = [np.flatnonzero(home.values == name) for name in DISTRICT_NAMES]
    ordered = np.concatenate(district_order)
    boundaries = np.cumsum([0] + [len(group) for group in district_order])
    centers = (boundaries[:-1] + boundaries[1:] - 1) / 2
    from matplotlib.colors import ListedColormap
    fig, (network, totals) = plt.subplots(1, 2, figsize=(9.4, 3.8), gridspec_kw={"width_ratios": [1.1, 1]})
    fig.subplots_adjust(left=.14, right=.97, top=.80, bottom=.22, wspace=.62)
    network.imshow(Lo[ordered][:, ordered].toarray() > 0, cmap=ListedColormap(["#f3f5f6", "#176080"]), interpolation="nearest")
    for border in boundaries[1:-1] - .5:
        network.axhline(border, color="black", lw=.8)
        network.axvline(border, color="black", lw=.8)
    counts = np.array([[Lo[source][:, target].nnz for target in district_order] for source in district_order])
    totals.imshow(counts, cmap="Blues", vmin=0)
    for row, counts_from in enumerate(counts):
        for column, count in enumerate(counts_from):
            totals.text(column, row, f"{count:,}".replace(",", " "), ha="center", va="center",
                        fontsize=13, color="white" if count > counts.max() * .55 else INK)
    for axis, ticks, title in [(network, centers, f"Направления трёх районов ({len(home)})"), (totals, range(3), "Число возможных пересадок между направлениями")]:
        axis.set_xticks(ticks, ["Прим.", "Петр.", "Колп."])
        axis.set_yticks(ticks, DISTRICT_NAMES, fontsize=8)
        axis.set_title(title, fontsize=9, pad=9)
        axis.set_xlabel("На какое направление")
        axis.grid(False)
    network.set_ylabel("С какого направления")
    fig.suptitle("Где можно пересесть с одного направления на другое", fontweight="bold", fontsize=13)
    anchor = int(np.argmax(np.asarray(Lo.sum(axis=1)).ravel()))
    neighbors = [home.index[index] for index in Lo[anchor].indices if home.index[index].split("/")[0] != home.index[anchor].split("/")[0]]
    example = f"Например, {home.index[anchor]} → {neighbors[0]}. " if neighbors else ""
    fig.text(.05,.015,"Одна синяя клетка слева — одна возможная пересадка при переходе до 300 м. " + example +
             "\nРайон направления определён по остановкам. Числа справа — количество синих клеток в каждом блоке.", fontsize=8)
    save(fig, "f2_route_graph")
