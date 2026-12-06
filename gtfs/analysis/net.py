"""Остановочные точки, графы маршрутов и поездки по расписанию."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from matplotlib.path import Path as Polygon
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components, shortest_path
from scipy.spatial import cKDTree

from .metrics import efficiency, mean_wait

R_NAME = 150     # Максимальное расстояние между одноимёнными площадками в паре (м).
R_WALK = 300     # Максимальный пеший переход при пересадке (м по прямой).
WALK_SPM = 1.0   # Секунд на метр по прямой при скорости 4.7 км/ч и поправке на обход 1.3.


def xy(lat, lon) -> np.ndarray:
    """Переводит широту и долготу в метры на широте Петербурга."""
    earth_radius_m = 6_371_000
    longitude_scale = np.cos(np.deg2rad(59.9))
    return earth_radius_m * np.c_[longitude_scale * np.deg2rad(lon), np.deg2rad(lat)]


def near_pairs(stops: pd.DataFrame, radius_m: float) -> pd.DataFrame:
    """Возвращает пары разных площадок в радиусе radius_m и расстояние в метрах в обе стороны."""
    coordinates = xy(stops.lat, stops.lon)
    first, second = cKDTree(coordinates).query_pairs(radius_m, output_type="ndarray").T
    east_west, north_south = (coordinates[first] - coordinates[second]).T
    distances = np.hypot(east_west, north_south)
    stop_ids = stops.index.values
    return pd.DataFrame({
        "from_node": np.r_[stop_ids[first], stop_ids[second]],
        "to_node": np.r_[stop_ids[second], stop_ids[first]],
        "distance_m": np.r_[distances, distances],
    })


def add_clusters(schedule, districts_path=None, r_name: float = R_NAME) -> pd.DataFrame:
    """Объединяет одноимённые площадки, связанные цепочкой пар на расстоянии до r_name метров.
    Записывает 'cluster_id' в остановки и события расписания и возвращает таблицу групп.
    """
    used = schedule.stops.index.isin(schedule.ev.stop_id)
    stops = schedule.stops.loc[used].copy()
    schedule.stops = stops
    pairs = near_pairs(stops, r_name)
    same_name = stops.name.reindex(pairs.from_node).values == stops.name.reindex(pairs.to_node).values
    pairs = pairs[same_name]
    position = pd.Series(np.arange(len(stops)), index=stops.index)
    endpoints = (position[pairs.from_node], position[pairs.to_node])
    adjacency = coo_matrix((np.ones(len(pairs)), endpoints), shape=(len(stops), len(stops)))
    stops["cluster_id"] = connected_components(adjacency, directed=False)[1]

    stops["district"] = ""
    if districts_path:
        with open(districts_path, encoding="utf-8") as geojson:
            districts = json.load(geojson)["features"]
        stop_coordinates = np.c_[stops.lon, stops.lat]
        for district in districts:
            boundary = Polygon(np.array(district["geometry"]["coordinates"][0]))
            stops.loc[boundary.contains_points(stop_coordinates), "district"] = district["properties"]["name"]

    schedule.ev["cluster_id"] = stops.cluster_id.reindex(schedule.ev.stop_id).values
    return stops.groupby("cluster_id").agg(
        name=("name", "first"), lat=("lat", "mean"), lon=("lon", "mean"),
        district=("district", "first"), n_ids=("name", "size"),
    )


def stop_graph(schedule) -> pd.DataFrame:
    """Соединяет соседние точки одного рейса. Вес ребра равен медиане времени в пути (с)."""
    events = schedule.ev
    same_trip = events.trip_id.eq(events.trip_id.shift(-1)).values[:-1]
    segments = pd.DataFrame({
        "from_node": events.cluster_id.values[:-1],
        "to_node": events.cluster_id.values[1:],
        "sec": events.arr.values[1:] - events.dep.values[:-1],
        "line": events.line.values[:-1],
    })
    segments = segments[same_trip & (segments.from_node != segments.to_node)]
    return segments.groupby(["from_node", "to_node"]).agg(
        sec=("sec", "median"), trips=("sec", "size"), lines=("line", "nunique"),
    ).reset_index()


def line_stops(schedule) -> pd.DataFrame:
    """Собирает площадки и их позиции по всем рейсам каждого направления."""
    return schedule.ev.drop_duplicates(["line", "stop_id", "seq"])[["line", "stop_id", "cluster_id", "seq"]]


def _walk_matrix(pairs, position, size):
    """Матрица N задаёт пешие переходы в обе стороны. Диагональ разрешает пересадку на месте."""
    diagonal = np.arange(size)
    row = np.r_[position.reindex(pairs.from_node).values, diagonal]
    col = np.r_[position.reindex(pairs.to_node).values, diagonal]
    return csr_matrix((np.ones(len(row)), (row, col)), shape=(size, size))


def route_graph(schedule, r_walk: float = R_WALK):
    """Граф направлений: L = (A.T @ N @ B) > 0.
    Строки A и B - площадки, столбцы - направления. A разрешает высадку после первой позиции,
    B - посадку до последней. N связывает площадки в пределах r_walk метров, включая переход на месте.
    Дуга из одного направления в другое означает, что есть место для пересадки. Время стыка проверяется отдельно.
    """
    positions = line_stops(schedule)
    lines = np.sort(positions.line.unique())
    stops = schedule.stops.index
    line_index = pd.Series(np.arange(len(lines)), index=lines)
    stop_index = pd.Series(np.arange(len(stops)), index=stops)
    sequence = positions.groupby("line").seq

    def stop_line_matrix(mask):
        selected = positions[mask]
        indices = (stop_index[selected.stop_id], line_index[selected.line])
        return csr_matrix((np.ones(len(selected)), indices), shape=(len(stops), len(lines)))

    # Высадка возможна после первой позиции, посадка - до последней.
    alighting = stop_line_matrix(positions.seq > sequence.transform("min"))
    boarding = stop_line_matrix(positions.seq < sequence.transform("max"))
    pairs = near_pairs(schedule.stops, r_walk) if r_walk > 0 else pd.DataFrame(columns=["from_node", "to_node"])
    walking = _walk_matrix(pairs, stop_index, len(stops))

    # Положительный элемент означает, что можно выйти, перейти и сесть на другое направление.
    route_edges = ((alighting.T @ walking @ boarding) > 0).astype(np.int8).tolil()
    route_edges.setdiag(0)
    return lines, route_edges.tocsr()


def rides(schedule, sources, r_walk: float = R_WALK) -> np.ndarray:
    """Минимальное число поездок от каждой точки sources до всех точек с учётом порядка остановок.
    Q[u, v] = 1, если в одном направлении точка u встречается раньше v. N задаёт пешие переходы между точками.
    Путь из k плеч существует, если ((Q @ N)^(k-1) @ Q)[u, v] > 0. Первые k-1 плеч заканчиваются
    переходом к следующей посадке, последнее плечо довозит до цели. Для разных достижимых точек
    число пересадок равно минимальному числу плеч минус один.
    """
    positions = line_stops(schedule)
    ordered_pairs = positions.merge(positions, on="line", suffixes=("", "_b"))
    ordered_pairs = ordered_pairs.loc[ordered_pairs.seq < ordered_pairs.seq_b, ["cluster_id", "cluster_id_b"]].drop_duplicates()
    cluster_count = int(schedule.stops.cluster_id.max()) + 1
    endpoints = (ordered_pairs.cluster_id, ordered_pairs.cluster_id_b)
    direct_rides = csr_matrix((np.ones(len(ordered_pairs)), endpoints), shape=(cluster_count, cluster_count))

    # Один шаг поиска включает поездку и переход к месту следующей посадки.
    nearby_pairs = near_pairs(schedule.stops, r_walk)
    walking = _walk_matrix(nearby_pairs, schedule.stops.cluster_id, cluster_count)
    ride_then_walk = ((direct_rides @ walking) > 0).astype(np.int8)
    ride_counts = shortest_path(ride_then_walk, method="D", unweighted=True, indices=sources)

    # Последнее плечо должно довезти до цели. Ходьба после него не входит в путь.
    rides_by_destination = direct_rides.tocsc()
    minimum_rides = np.full(ride_counts.shape, np.inf)
    for destination in range(cluster_count):
        start, end = rides_by_destination.indptr[destination:destination + 2]
        last_boarding_points = rides_by_destination.indices[start:end]
        if len(last_boarding_points):
            minimum_rides[:, destination] = 1 + ride_counts[:, last_boarding_points].min(axis=1)
    minimum_rides[np.arange(len(sources)), sources] = 0
    return minimum_rides


def later(schedule, rows, back: bool = False):
    """Для каждой строки возвращает пары с последующими событиями того же рейса.
    При back=True берёт предыдущие события. Строки расписания упорядочены по рейсу и позиции.
    """
    if not hasattr(schedule, "_end"):
        trip_ends = np.flatnonzero(schedule.ev["last"].values)
        trip_lengths = np.diff(trip_ends, prepend=-1)
        trip_starts = trip_ends + 1 - trip_lengths
        schedule._end = np.repeat(trip_ends, trip_lengths)
        schedule._start = np.repeat(trip_starts, trip_lengths)

    rows = np.asarray(rows)
    match_counts = rows - schedule._start[rows] if back else schedule._end[rows] - rows
    source_rows = np.repeat(rows, match_counts)
    # Для каждой исходной строки отсчитываем соседей заново: 1, 2, ...
    group_starts = np.cumsum(match_counts) - match_counts
    offsets = np.arange(match_counts.sum()) - np.repeat(group_starts, match_counts) + 1
    matched_rows = source_rows - offsets if back else source_rows + offsets
    return source_rows, matched_rows


def direct(schedule, origin_stops, destination_stops) -> pd.DataFrame:
    """Для каждого прямого рейса выбирает самое раннее прибытие к цели."""
    events = schedule.ev
    can_board = events.stop_id.isin(origin_stops) & ~events["last"]
    boarding_rows, alighting_rows = later(schedule, np.flatnonzero(can_board))
    at_destination = events.stop_id.isin(destination_stops).values[alighting_rows]
    boarding_rows = boarding_rows[at_destination]
    alighting_rows = alighting_rows[at_destination]
    journeys = pd.DataFrame({
        "trip_id": events.trip_id.values[boarding_rows], "line": events.line.values[boarding_rows],
        "dep": events.dep.values[boarding_rows], "arr": events.arr.values[alighting_rows],
    })
    by_arrival = journeys.sort_values(["arr", "dep"], ascending=[True, False])
    return by_arrival.drop_duplicates("trip_id").sort_values("dep", ignore_index=True)


def walk_table(schedule, r_walk: float = R_WALK) -> pd.DataFrame:
    """Возвращает время перехода между площадками в секундах. Пересадка на месте занимает 0 секунд."""
    nearby_pairs = near_pairs(schedule.stops, r_walk)
    same_stop = pd.DataFrame({"from_node": schedule.stops.index, "to_node": schedule.stops.index, "distance_m": 0.0})
    walks = pd.concat([nearby_pairs, same_stop], ignore_index=True)
    walks["walk_seconds"] = walks.distance_m * WALK_SPM
    return walks[["from_node", "to_node", "walk_seconds"]]


def one_transfer(schedule, origin_stops, destination_stops, slack: float, walk: pd.DataFrame, skip_lines=()) -> pd.DataFrame:
    """Допустимые поездки A -> B ровно с одной пересадкой. Для каждого рейса из A перебираем места высадки
    после A (via). Оттуда идём до площадки второй посадки (to_node) по таблице walk.
    Готовность к посадке: ready = arr1 + walk_seconds + slack. Все времена и запас заданы в секундах.
    Сесть можно при dep2 >= ready. На втором плече исключаем первое направление и направления из skip_lines
    (обычно прямые A -> B). Для каждого рейса первого плеча выбираем самое раннее прибытие в B.
    Результат хранит рейс trip_id, направления line и line2, площадки via и to_node, времена dep, arr1, dep2, arr.
    wait = dep2 - ready показывает ожидание после перехода и запаса.
    """
    events = schedule.ev
    can_board = events.stop_id.isin(origin_stops) & ~events["last"]
    boarding_rows, alighting_rows = later(schedule, np.flatnonzero(can_board))
    first_leg = pd.DataFrame({
        "trip_id": events.trip_id.values[boarding_rows], "line": events.line.values[boarding_rows],
        "dep": events.dep.values[boarding_rows], "via": events.stop_id.values[alighting_rows],
        "arr1": events.arr.values[alighting_rows],
    }).merge(walk, left_on="via", right_on="from_node")
    first_leg["ready"] = first_leg.arr1 + first_leg.walk_seconds + slack

    # Идём от цели назад по рейсу, чтобы найти все места посадки на второе плечо.
    can_arrive = events.stop_id.isin(destination_stops) & ~events.line.isin(list(skip_lines))
    destination_rows, transfer_rows = later(schedule, np.flatnonzero(can_arrive), back=True)
    second_leg = pd.DataFrame({
        "to_node": events.stop_id.values[transfer_rows], "dep2": events.dep.values[transfer_rows],
        "arr": events.arr.values[destination_rows], "line2": events.line.values[destination_rows],
    }).sort_values(["to_node", "dep2", "arr"])

    matches = []
    for first_line, boarding in first_leg.sort_values("ready").groupby("line"):
        allowed = second_leg[second_leg.line2 != first_line]
        # Пропускаем рейс, если более позднее отправление с этой площадки привезёт раньше.
        best_arrival = allowed.iloc[::-1].groupby("to_node").arr.cummin().iloc[::-1]
        allowed = allowed[allowed.arr <= best_arrival].sort_values(["dep2", "arr"])
        # Сесть можно начиная с 'ready', в том числе ровно в этот момент.
        matches.append(pd.merge_asof(
            boarding, allowed, by="to_node", left_on="ready", right_on="dep2", direction="forward",
        ))

    columns = ["trip_id", "line", "line2", "via", "to_node", "dep", "arr1", "dep2", "arr", "wait"]
    if not matches: return pd.DataFrame(columns=columns)
    connections = pd.concat(matches, ignore_index=True).dropna(subset=["arr"])
    connections["wait"] = connections.dep2 - connections.ready
    best_per_trip = connections.sort_values(["arr", "wait"]).drop_duplicates("trip_id")
    return best_per_trip.sort_values("dep", ignore_index=True)[columns]


def stop_metrics(schedule, cluster_id: int, window_start: float, window_end: float) -> dict:
    """S1 и S2 для остановочной точки и окна [window_start, window_end).
    Рейсы идут 'в одну сторону', если довозят без пересадки до одной и той же точки высадки.
    Для каждой такой цели объединяем отправления всех подходящих рейсов. S1 - среднее ожидание в секундах
    по целям с отправлением в окне. S2 - среднее по целям, где определена равномерность M2 объединённого потока.
    При равных интервалах M2 = 1. Для пуассоновского потока ориентир близок к 0.5 на длинном окне.
    Если рейсы идут 'паровозиком', короткие интервалы сменяются длинными, и M2 снижается.
    """
    events = schedule.ev
    can_board = (events.cluster_id == cluster_id) & ~events["last"]
    boarding_rows, alighting_rows = later(schedule, np.flatnonzero(can_board))
    journeys = pd.DataFrame({
        "trip_id": events.trip_id.values[boarding_rows], "line": events.line.values[boarding_rows],
        "dep": events.dep.values[boarding_rows], "cluster_id_b": events.cluster_id.values[alighting_rows],
    })
    journeys = journeys[journeys.cluster_id_b != cluster_id].drop_duplicates(["trip_id", "cluster_id_b"])

    # Выбираем цели с отправлениями в окне. Для интервалов на границах берём и соседние рейсы.
    departures_in_window = journeys[(journeys.dep >= window_start) & (journeys.dep < window_end)]
    journeys = journeys[journeys.cluster_id_b.isin(departures_in_window.cluster_id_b.unique())]
    if journeys.empty:
        return {"S1": np.nan, "S2": np.nan, "S1_one": np.nan, "targets": 0, "lines": 0, "dep_h": 0.0}

    def average_wait(departures):
        return mean_wait(departures.values, window_start, window_end)

    target_metrics = journeys.groupby("cluster_id_b").dep.agg(
        ew=average_wait,
        eta=lambda departures: efficiency(departures.values, window_start, window_end),
    )
    wait_by_line = journeys.groupby(["cluster_id_b", "line"]).dep.agg(average_wait)
    # Для S1_one пассажир заранее выбирает одно направление для каждой цели.
    best_line_wait = wait_by_line.groupby("cluster_id_b").min()
    return {
        "S1": target_metrics.ew.mean(), "S2": target_metrics.eta.mean(), "S1_one": best_line_wait.mean(),
        "targets": len(target_metrics), "lines": departures_in_window.line.nunique(),
        "dep_h": departures_in_window.trip_id.nunique() / (window_end - window_start) * 3600,
        "by_target": target_metrics,
    }
