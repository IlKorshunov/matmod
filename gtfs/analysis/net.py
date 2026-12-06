from __future__ import annotations

import json

import numpy as np
import pandas as pd
from matplotlib.path import Path as Polygon
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components, shortest_path
from scipy.spatial import cKDTree

from .metrics import efficiency, mean_wait

R_NAME = 150     # м: остановки с одинаковым названием ближе R_NAME — одна точка для пассажира
R_WALK = 300     # м: пешком между остановками при пересадке
WALK_SPM = 1.0   # с на метр по прямой: 4.7 км/ч и коэффициент непрямолинейности 1.3


def xy(lat, lon) -> np.ndarray:
    return 6371000 * np.c_[np.cos(np.deg2rad(59.9)) * np.deg2rad(lon), np.deg2rad(lat)]


def near_pairs(stops: pd.DataFrame, radius_m: float) -> pd.DataFrame:
    """Все пары остановок ближе radius_m метров (в обе стороны, без пар «сама с собой»): from_node, to_node, distance_m."""
    coordinates = xy(stops.lat, stops.lon)
    ij = cKDTree(coordinates).query_pairs(radius_m, output_type="ndarray")
    distances = np.hypot(*(coordinates[ij[:, 0]] - coordinates[ij[:, 1]]).T)
    ids = stops.index.values
    return pd.DataFrame({"from_node": np.r_[ids[ij[:, 0]], ids[ij[:, 1]]], "to_node": np.r_[ids[ij[:, 1]], ids[ij[:, 0]]], "distance_m": np.r_[distances, distances]})


def add_clusters(schedule, districts_path=None, r_name: float = R_NAME) -> pd.DataFrame:
    """Правило объединения: компоненты связности графа «одинаковое нормализованное название и расстояние <= r_name».
    Добавляет schedule.stops.cluster_id, schedule.ev.cluster_id, schedule.stops.district; возвращает таблицу точек (кластеров)."""
    st = schedule.stops = schedule.stops.loc[schedule.stops.index.isin(schedule.ev.stop_id)].copy()
    nearby_pairs = near_pairs(st, r_name)
    nearby_pairs = nearby_pairs[st.name.reindex(nearby_pairs.from_node).values == st.name.reindex(nearby_pairs.to_node).values]
    pos = pd.Series(np.arange(len(st)), st.index)
    adjacency = coo_matrix((np.ones(len(nearby_pairs)), (pos[nearby_pairs.from_node], pos[nearby_pairs.to_node])), shape=(len(st),) * 2)
    st["cluster_id"] = connected_components(adjacency, directed=False)[1]
    st["district"] = ""
    if districts_path:
        for district_feature in json.load(open(districts_path, encoding="utf-8"))["features"]:
            inside = Polygon(np.array(district_feature["geometry"]["coordinates"][0])).contains_points(np.c_[st.lon, st.lat])
            st.loc[inside, "district"] = district_feature["properties"]["name"]
    schedule.ev["cluster_id"] = st.cluster_id.reindex(schedule.ev.stop_id).values
    return st.groupby("cluster_id").agg(name=("name", "first"), lat=("lat", "mean"), lon=("lon", "mean"),
                               district=("district", "first"), n_ids=("name", "size"))


def stop_graph(schedule) -> pd.DataFrame:
    """Граф остановок: дуга u -> v для каждой пары соседних точек рейса; вес — медианное время по расписанию."""
    events = schedule.ev
    nxt = events.trip_id.eq(events.trip_id.shift(-1)).values
    segments = pd.DataFrame({"from_node": events.cluster_id.values[:-1], "to_node": events.cluster_id.values[1:], "sec": events.arr.values[1:] - events.dep.values[:-1],
                      "line": events.line.values[:-1]})[nxt[:-1]]
    segments = segments[segments.from_node != segments.to_node]
    return segments.groupby(["from_node", "to_node"]).agg(sec=("sec", "median"), trips=("sec", "size"), lines=("line", "nunique")).reset_index()


def line_stops(schedule) -> pd.DataFrame:
    """Порядок остановок каждого направления: line, stop_id, cluster_id, seq (объединение по всем рейсам направления)."""
    return schedule.ev.drop_duplicates(["line", "stop_id", "seq"])[["line", "stop_id", "cluster_id", "seq"]]


def _walk_matrix(pairs, position, size):
    """Двусторонняя матрица ходьбы с диагональю для пересадки на месте."""
    diagonal = np.arange(size)
    row = np.r_[position.reindex(pairs.from_node).values, diagonal]
    col = np.r_[position.reindex(pairs.to_node).values, diagonal]
    return csr_matrix((np.ones(len(row)), (row, col)), shape=(size, size))


def route_graph(schedule, r_walk: float = R_WALK):
    """Граф маршрутов (двойственный): дуга l1 -> l2, если с l1 можно выйти (не на первой остановке) и в пределах
    r_walk метров сесть на l2 (не на последней). Матрично: L = Aᵀ·N·B > 0, где A, B — инцидентности
    «остановка × направление» для высадки и посадки, N — «пешком не дальше r_walk»."""
    ls = line_stops(schedule)
    lines, stops = np.sort(ls.line.unique()), schedule.stops.index.values
    li, si = pd.Series(np.arange(len(lines)), lines), pd.Series(np.arange(len(stops)), stops)
    edge = ls.groupby("line").seq.agg(["min", "max"]).reindex(ls.line)

    def inc(mask):
        eligible_stops = ls[mask]
        return csr_matrix((np.ones(len(eligible_stops)), (si[eligible_stops.stop_id], li[eligible_stops.line])), shape=(len(stops), len(lines)))

    alighting, boarding = inc(ls.seq.values > edge["min"].values), inc(ls.seq.values < edge["max"].values)
    nearby_pairs = near_pairs(schedule.stops, r_walk) if r_walk > 0 else pd.DataFrame({"from_node": [], "to_node": []})
    walking = _walk_matrix(nearby_pairs, si, len(stops))
    route_edges = ((alighting.T @ walking @ boarding) > 0).astype(np.int8).tolil()
    route_edges.setdiag(0)
    return lines, route_edges.tocsr()


def rides(schedule, sources, r_walk: float = R_WALK) -> np.ndarray:
    """Точное минимальное число поездок от точек sources до всех точек с учётом порядка остановок
    (число пересадок = число поездок - 1). Q[u, v] = 1, если какое-то направление проходит u раньше v;
    N — пеший переход между поездками. Поездка из k плеч существует, если (Q·N)^(k-1)·Q[u, v] > 0."""
    ls = line_stops(schedule)
    ordered_pairs = ls.merge(ls, on="line", suffixes=("", "_b"))
    ordered_pairs = ordered_pairs[ordered_pairs.seq < ordered_pairs.seq_b][["cluster_id", "cluster_id_b"]].drop_duplicates()
    cluster_count = int(schedule.stops.cluster_id.max()) + 1
    direct_rides = csr_matrix((np.ones(len(ordered_pairs)), (ordered_pairs.cluster_id, ordered_pairs.cluster_id_b)), shape=(cluster_count, cluster_count))
    nearby_pairs, stop_clusters = near_pairs(schedule.stops, r_walk), schedule.stops.cluster_id
    walking = _walk_matrix(nearby_pairs, stop_clusters, cluster_count)
    ride_counts = shortest_path(((direct_rides @ walking) > 0).astype(np.int8), method="D", unweighted=True, indices=sources)
    Qc, out = direct_rides.tocsc(), np.full(ride_counts.shape, np.inf)
    for destination in range(cluster_count):                                            # последнее плечо без пешего перехода
        predecessors = Qc.indices[Qc.indptr[destination]:Qc.indptr[destination + 1]]
        if len(predecessors):
            out[:, destination] = 1 + ride_counts[:, predecessors].min(axis=1)
    out[np.arange(len(sources)), sources] = 0
    return out


# ---------------------------------------------------------------- поездки по расписанию
def later(schedule, rows, back: bool = False):
    """Пары номеров событий (i, j): i из rows, j — все более поздние (back=True — более ранние) события того же рейса.
    События в schedule.ev упорядочены по (рейс, seq), поэтому это чистая индексная арифметика без соединений таблиц."""
    if not hasattr(schedule, "_end"):
        last = schedule.ev["last"].values
        first = np.r_[True, last[:-1]]
        schedule._end = np.flatnonzero(last)[np.cumsum(last) - last]
        schedule._start = np.flatnonzero(first)[np.cumsum(first) - 1]
    rows = np.asarray(rows)
    match_counts = (rows - schedule._start[rows]) if back else (schedule._end[rows] - rows)
    source_rows = np.repeat(rows, match_counts)
    offsets = np.arange(match_counts.sum()) - np.repeat(np.cumsum(match_counts) - match_counts, match_counts) + 1
    return source_rows, (source_rows - offsets if back else source_rows + offsets)


def direct(schedule, origin_stops, destination_stops) -> pd.DataFrame:
    """Прямые поездки из точки A в точку B (множества stop_id): по строке на рейс — dep из A, arr в B, line."""
    events = schedule.ev
    boarding_rows, alighting_rows = later(schedule, np.flatnonzero(events.stop_id.isin(origin_stops).values & ~events["last"].values))
    ok = events.stop_id.isin(destination_stops).values[alighting_rows]
    journeys = pd.DataFrame({"trip_id": events.trip_id.values[boarding_rows[ok]], "line": events.line.values[boarding_rows[ok]], "dep": events.dep.values[boarding_rows[ok]], "arr": events.arr.values[alighting_rows[ok]]})
    return journeys.sort_values(["arr", "dep"], ascending=[True, False]).drop_duplicates("trip_id").sort_values("dep", ignore_index=True)


def walk_table(schedule, r_walk: float = R_WALK) -> pd.DataFrame:
    """Пешие переходы при пересадке: from_node, to_node, walk_seconds (секунды); остановка сама с собой — 0 с."""
    nearby_pairs = near_pairs(schedule.stops, r_walk)
    same = pd.DataFrame({"from_node": schedule.stops.index, "to_node": schedule.stops.index, "distance_m": 0.0})
    return pd.concat([nearby_pairs, same], ignore_index=True).assign(walk_seconds=lambda pairs: pairs.distance_m * WALK_SPM)[["from_node", "to_node", "walk_seconds"]]


def one_transfer(schedule, origin_stops, destination_stops, slack: float, walk: pd.DataFrame, skip_lines=()) -> pd.DataFrame:
    """Допустимые поездки A -> B ровно с одной пересадкой. Для каждого рейса первого плеча и каждой остановки x
    после A: пешком до x' (таблица walk), готовность в arr(x) + w + slack, далее лучший по прибытию рейс от x' до B.
    Возвращает лучший вариант на рейс первого плеча: dep, arr1, dep2, arr, line, line2, via, wait (сверх запаса).
    skip_lines — направления, которые нельзя использовать на втором плече (обычно прямые A -> B)."""
    events = schedule.ev
    boarding_rows, alighting_rows = later(schedule, np.flatnonzero(events.stop_id.isin(origin_stops).values & ~events["last"].values))
    leg1 = pd.DataFrame({"trip_id": events.trip_id.values[boarding_rows], "line": events.line.values[boarding_rows], "dep": events.dep.values[boarding_rows],
                         "via": events.stop_id.values[alighting_rows], "arr1": events.arr.values[alighting_rows]}).merge(walk, left_on="via", right_on="from_node")
    leg1["ready"] = leg1.arr1 + leg1.walk_seconds + slack
    destination_rows, transfer_rows = later(schedule, np.flatnonzero(events.stop_id.isin(destination_stops).values & ~events.line.isin(list(skip_lines)).values), back=True)
    leg2 = pd.DataFrame({"to_node": events.stop_id.values[transfer_rows], "dep2": events.dep.values[transfer_rows], "arr": events.arr.values[destination_rows], "line2": events.line.values[destination_rows]})
    leg2 = leg2.sort_values(["to_node", "dep2", "arr"])
    leg2 = leg2[leg2.arr <= leg2[::-1].groupby("to_node").arr.cummin()[::-1]]            # только недоминируемые рейсы
    connections = pd.merge_asof(leg1.sort_values("ready"), leg2.sort_values("dep2"), left_on="ready", right_on="dep2",
                      by="to_node", direction="forward").dropna(subset=["arr"])
    connections = connections[connections.line != connections.line2].assign(wait=lambda candidates: candidates.dep2 - candidates.ready)
    connections = connections.sort_values(["arr", "wait"]).drop_duplicates("trip_id").sort_values("dep", ignore_index=True)
    return connections[["trip_id", "line", "line2", "via", "to_node", "dep", "arr1", "dep2", "arr", "wait"]]


# ---------------------------------------------------------------- показатели остановки
def stop_metrics(schedule, cluster_id: int, window_start: float, window_end: float) -> dict:
    """S1, S2 для точки c в окне [a, b]. «В одну сторону» = довозят без пересадки до одной и той же точки B.
    Для каждой цели B поток всех подходящих рейсов объединяется; S1 — среднее по целям ожидание,
    S2 — средний по целям КПД объединённого потока (1 — равномерно, 0.5 — случайно, меньше — «паровозик»)."""
    events = schedule.ev
    boarding_rows, alighting_rows = later(schedule, np.flatnonzero((events.cluster_id.values == cluster_id) & ~events["last"].values))
    journeys = pd.DataFrame({"trip_id": events.trip_id.values[boarding_rows], "line": events.line.values[boarding_rows], "dep": events.dep.values[boarding_rows], "cluster_id_b": events.cluster_id.values[alighting_rows]})
    journeys = journeys[journeys.cluster_id_b != cluster_id].drop_duplicates(["trip_id", "cluster_id_b"])
    live = journeys[(journeys.dep >= window_start) & (journeys.dep < window_end)]
    journeys = journeys[journeys.cluster_id_b.isin(live.cluster_id_b.unique())]
    if journeys.empty:
        return {"S1": np.nan, "S2": np.nan, "S1_one": np.nan, "targets": 0, "lines": 0, "dep_h": 0.0}
    target_metrics = journeys.groupby("cluster_id_b").dep.agg(
        ew=lambda departures: mean_wait(departures.values, window_start, window_end),
        eta=lambda departures: efficiency(departures.values, window_start, window_end),
    )
    one = journeys.groupby(["cluster_id_b", "line"]).dep.agg(lambda departure_times: mean_wait(departure_times.values, window_start, window_end)).groupby("cluster_id_b").min()
    return {"S1": target_metrics.ew.mean(), "S2": target_metrics.eta.mean(), "S1_one": one.mean(), "targets": len(target_metrics),
            "lines": live.line.nunique(), "dep_h": live.trip_id.nunique() / (window_end - window_start) * 3600, "by_target": target_metrics}
            
