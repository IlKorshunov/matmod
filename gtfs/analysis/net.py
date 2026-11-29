"""Задания 2, 4, 5. Сеть: объединение остановок, граф остановок, граф маршрутов, поездки по расписанию.
Геометрия считается в метрах в локальной проекции (равнопромежуточная вокруг 59.9° с. ш.; на масштабе
города ошибка меньше 0.1 %). Пешеходные пары ищутся KD-деревом, матрицы графов — разреженные.
"""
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


def near_pairs(stops: pd.DataFrame, r: float) -> pd.DataFrame:
    """Все пары остановок ближе r метров (в обе стороны, без пар «сама с собой»): u, v, d."""
    P = xy(stops.lat, stops.lon)
    ij = cKDTree(P).query_pairs(r, output_type="ndarray")
    d = np.hypot(*(P[ij[:, 0]] - P[ij[:, 1]]).T)
    ids = stops.index.values
    return pd.DataFrame({"u": np.r_[ids[ij[:, 0]], ids[ij[:, 1]]], "v": np.r_[ids[ij[:, 1]], ids[ij[:, 0]]], "d": np.r_[d, d]})


def add_clusters(S, districts_path=None, r_name: float = R_NAME) -> pd.DataFrame:
    """Правило объединения: компоненты связности графа «одинаковое нормализованное название и расстояние <= r_name».
    Добавляет S.stops.c, S.ev.c, S.stops.district; возвращает таблицу точек (кластеров)."""
    st = S.stops = S.stops.loc[S.stops.index.isin(S.ev.stop_id)].copy()
    p = near_pairs(st, r_name)
    p = p[st.name.reindex(p.u).values == st.name.reindex(p.v).values]
    pos = pd.Series(np.arange(len(st)), st.index)
    g = coo_matrix((np.ones(len(p)), (pos[p.u], pos[p.v])), shape=(len(st),) * 2)
    st["c"] = connected_components(g, directed=False)[1]
    st["district"] = ""
    if districts_path:
        for f in json.load(open(districts_path, encoding="utf-8"))["features"]:
            inside = Polygon(np.array(f["geometry"]["coordinates"][0])).contains_points(np.c_[st.lon, st.lat])
            st.loc[inside, "district"] = f["properties"]["name"]
    S.ev["c"] = st.c.reindex(S.ev.stop_id).values
    return st.groupby("c").agg(name=("name", "first"), lat=("lat", "mean"), lon=("lon", "mean"),
                               district=("district", "first"), n_ids=("name", "size"))


# ---------------------------------------------------------------- графы
def stop_graph(S) -> pd.DataFrame:
    """Граф остановок: дуга u -> v для каждой пары соседних точек рейса; вес — медианное время по расписанию."""
    e = S.ev
    nxt = e.trip_id.eq(e.trip_id.shift(-1)).values
    g = pd.DataFrame({"u": e.c.values[:-1], "v": e.c.values[1:], "sec": e.arr.values[1:] - e.dep.values[:-1],
                      "line": e.line.values[:-1]})[nxt[:-1]]
    g = g[g.u != g.v]
    return g.groupby(["u", "v"]).agg(sec=("sec", "median"), trips=("sec", "size"), lines=("line", "nunique")).reset_index()


def line_stops(S) -> pd.DataFrame:
    """Порядок остановок каждого направления: line, stop_id, c, seq (объединение по всем рейсам направления)."""
    return S.ev.drop_duplicates(["line", "stop_id", "seq"])[["line", "stop_id", "c", "seq"]]


def _walk_matrix(pairs, position, size):
    """Двусторонняя матрица ходьбы с диагональю для пересадки на месте."""
    diagonal = np.arange(size)
    row = np.r_[position.reindex(pairs.u).values, diagonal]
    col = np.r_[position.reindex(pairs.v).values, diagonal]
    return csr_matrix((np.ones(len(row)), (row, col)), shape=(size, size))


def route_graph(S, r_walk: float = R_WALK):
    """Граф маршрутов (двойственный): дуга l1 -> l2, если с l1 можно выйти (не на первой остановке) и в пределах
    r_walk метров сесть на l2 (не на последней). Матрично: L = Aᵀ·N·B > 0, где A, B — инцидентности
    «остановка × направление» для высадки и посадки, N — «пешком не дальше r_walk»."""
    ls = line_stops(S)
    lines, stops = np.sort(ls.line.unique()), S.stops.index.values
    li, si = pd.Series(np.arange(len(lines)), lines), pd.Series(np.arange(len(stops)), stops)
    edge = ls.groupby("line").seq.agg(["min", "max"]).reindex(ls.line)

    def inc(mask):
        x = ls[mask]
        return csr_matrix((np.ones(len(x)), (si[x.stop_id], li[x.line])), shape=(len(stops), len(lines)))

    A, B = inc(ls.seq.values > edge["min"].values), inc(ls.seq.values < edge["max"].values)
    p = near_pairs(S.stops, r_walk) if r_walk > 0 else pd.DataFrame({"u": [], "v": []})
    N = _walk_matrix(p, si, len(stops))
    L = ((A.T @ N @ B) > 0).astype(np.int8).tolil()
    L.setdiag(0)
    return lines, L.tocsr()


def rides(S, sources, r_walk: float = R_WALK) -> np.ndarray:
    """Точное минимальное число поездок от точек sources до всех точек с учётом порядка остановок
    (число пересадок = число поездок - 1). Q[u, v] = 1, если какое-то направление проходит u раньше v;
    N — пеший переход между поездками. Поездка из k плеч существует, если (Q·N)^(k-1)·Q[u, v] > 0."""
    ls = line_stops(S)
    q = ls.merge(ls, on="line", suffixes=("", "_b"))
    q = q[q.seq < q.seq_b][["c", "c_b"]].drop_duplicates()
    n = int(S.stops.c.max()) + 1
    Q = csr_matrix((np.ones(len(q)), (q.c, q.c_b)), shape=(n, n))
    p, c = near_pairs(S.stops, r_walk), S.stops.c
    N = _walk_matrix(p, c, n)
    D = shortest_path(((Q @ N) > 0).astype(np.int8), method="D", unweighted=True, indices=sources)
    Qc, out = Q.tocsc(), np.full(D.shape, np.inf)
    for v in range(n):                                            # последнее плечо без пешего перехода
        u = Qc.indices[Qc.indptr[v]:Qc.indptr[v + 1]]
        if len(u):
            out[:, v] = 1 + D[:, u].min(axis=1)
    out[np.arange(len(sources)), sources] = 0
    return out


# ---------------------------------------------------------------- поездки по расписанию
def later(S, rows, back: bool = False):
    """Пары номеров событий (i, j): i из rows, j — все более поздние (back=True — более ранние) события того же рейса.
    События в S.ev упорядочены по (рейс, seq), поэтому это чистая индексная арифметика без соединений таблиц."""
    if not hasattr(S, "_end"):
        last = S.ev["last"].values
        first = np.r_[True, last[:-1]]
        S._end = np.flatnonzero(last)[np.cumsum(last) - last]
        S._start = np.flatnonzero(first)[np.cumsum(first) - 1]
    rows = np.asarray(rows)
    n = (rows - S._start[rows]) if back else (S._end[rows] - rows)
    i = np.repeat(rows, n)
    k = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + 1
    return i, (i - k if back else i + k)


def direct(S, A, B) -> pd.DataFrame:
    """Прямые поездки из точки A в точку B (множества stop_id): по строке на рейс — dep из A, arr в B, line."""
    e = S.ev
    i, j = later(S, np.flatnonzero(e.stop_id.isin(A).values & ~e["last"].values))
    ok = e.stop_id.isin(B).values[j]
    m = pd.DataFrame({"trip_id": e.trip_id.values[i[ok]], "line": e.line.values[i[ok]], "dep": e.dep.values[i[ok]], "arr": e.arr.values[j[ok]]})
    return m.sort_values(["arr", "dep"], ascending=[True, False]).drop_duplicates("trip_id").sort_values("dep", ignore_index=True)


def walk_table(S, r_walk: float = R_WALK) -> pd.DataFrame:
    """Пешие переходы при пересадке: u, v, w (секунды); остановка сама с собой — 0 с."""
    p = near_pairs(S.stops, r_walk)
    same = pd.DataFrame({"u": S.stops.index, "v": S.stops.index, "d": 0.0})
    return pd.concat([p, same], ignore_index=True).assign(w=lambda t: t.d * WALK_SPM)[["u", "v", "w"]]


def one_transfer(S, A, B, slack: float, walk: pd.DataFrame, skip_lines=()) -> pd.DataFrame:
    """Допустимые поездки A -> B ровно с одной пересадкой. Для каждого рейса первого плеча и каждой остановки x
    после A: пешком до x' (таблица walk), готовность в arr(x) + w + slack, далее лучший по прибытию рейс от x' до B.
    Возвращает лучший вариант на рейс первого плеча: dep, arr1, dep2, arr, line, line2, via, wait (сверх запаса).
    skip_lines — направления, которые нельзя использовать на втором плече (обычно прямые A -> B)."""
    e = S.ev
    i, j = later(S, np.flatnonzero(e.stop_id.isin(A).values & ~e["last"].values))
    leg1 = pd.DataFrame({"trip_id": e.trip_id.values[i], "line": e.line.values[i], "dep": e.dep.values[i],
                         "via": e.stop_id.values[j], "arr1": e.arr.values[j]}).merge(walk, left_on="via", right_on="u")
    leg1["ready"] = leg1.arr1 + leg1.w + slack
    i, j = later(S, np.flatnonzero(e.stop_id.isin(B).values & ~e.line.isin(list(skip_lines)).values), back=True)
    leg2 = pd.DataFrame({"v": e.stop_id.values[j], "dep2": e.dep.values[j], "arr": e.arr.values[i], "line2": e.line.values[i]})
    leg2 = leg2.sort_values(["v", "dep2", "arr"])
    leg2 = leg2[leg2.arr <= leg2[::-1].groupby("v").arr.cummin()[::-1]]            # только недоминируемые рейсы
    t = pd.merge_asof(leg1.sort_values("ready"), leg2.sort_values("dep2"), left_on="ready", right_on="dep2",
                      by="v", direction="forward").dropna(subset=["arr"])
    t = t[t.line != t.line2].assign(wait=lambda x: x.dep2 - x.ready)
    t = t.sort_values(["arr", "wait"]).drop_duplicates("trip_id").sort_values("dep", ignore_index=True)
    return t[["trip_id", "line", "line2", "via", "v", "dep", "arr1", "dep2", "arr", "wait"]]


# ---------------------------------------------------------------- показатели остановки
def stop_metrics(S, c: int, a: float, b: float) -> dict:
    """S1, S2 для точки c в окне [a, b]. «В одну сторону» = довозят без пересадки до одной и той же точки B.
    Для каждой цели B поток всех подходящих рейсов объединяется; S1 — среднее по целям ожидание,
    S2 — средний по целям КПД объединённого потока (1 — равномерно, 0.5 — случайно, меньше — «паровозик»)."""
    e = S.ev
    i, j = later(S, np.flatnonzero((e.c.values == c) & ~e["last"].values))
    d = pd.DataFrame({"trip_id": e.trip_id.values[i], "line": e.line.values[i], "dep": e.dep.values[i], "c_b": e.c.values[j]})
    d = d[d.c_b != c].drop_duplicates(["trip_id", "c_b"])
    live = d[(d.dep >= a) & (d.dep < b)]
    d = d[d.c_b.isin(live.c_b.unique())]
    if d.empty:
        return {"S1": np.nan, "S2": np.nan, "S1_one": np.nan, "targets": 0, "lines": 0, "dep_h": 0.0}
    t = d.groupby("c_b").dep.agg(ew=lambda s: mean_wait(s.values, a, b), eta=lambda s: efficiency(s.values, a, b))
    one = d.groupby(["c_b", "line"]).dep.agg(lambda s: mean_wait(s.values, a, b)).groupby("c_b").min()
    return {"S1": t.ew.mean(), "S2": t.eta.mean(), "S1_one": one.mean(), "targets": len(t),
            "lines": live.line.nunique(), "dep_h": live.trip_id.nunique() / (b - a) * 3600, "by_target": t}
            
