"""Обновить данные двух автономных HTML после пересчёта таблиц: python -m report.refresh_html."""
import json
import re

import numpy as np
import pandas as pd
import psycopg

from gtfs.analysis import net
from gtfs.config import DISTRICTS, FEED, MODEL_DB, RES, TABLE_DIR
from gtfs.experiments.policies import version
from gtfs.schedule import own_lines, ref_stops, sched


def update_page(filename, fields, tables=None):
    """Заменяет данные в JSON-блоке страницы, сохраняя её интерфейс."""
    path = RES / filename
    page = path.read_text(encoding="utf-8")
    payload = re.search(r'<script[^>]*\bid="payload"[^>]*>(.*?)</script>', page, re.S)
    data = json.loads(payload[1])
    data.update(fields)
    if tables: data["results"].update(tables)
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    path.write_text(page[:payload.start(1)] + encoded + page[payload.end(1):], encoding="utf-8")


def refresh_map(clusters, legs):
    city = pd.read_csv(TABLE_DIR / "t7_city_points.csv", keep_default_na=False, na_values=[""]).set_index("c")
    if not city.index.equals(clusters.index) or not city.name.equals(clusters.name): raise ValueError("Пересчитайте городские точки командой python run.py 7")
    points = pd.DataFrame({
        "id": city.index, "lat": city.lat.round(5), "lon": city.lon.round(5), "name": city.name.str.title(),
        "S1": city["S1, мин"].round(2), "S2": city.S2.round(3), "частота": city["отпр./ч"].round(1),
        "направлений": city.маршрутов, "район": city.district.fillna(""),
    })
    links = legs[["from_node", "to_node"]].to_numpy(dtype=int)
    update_page("map.html", {"points": json.loads(points.to_json(orient="values", force_ascii=False)),
                             "edges": np.unique(np.sort(links, axis=1), axis=0).tolist(),
                             "geo": json.loads(DISTRICTS.read_text(encoding="utf-8"))})


def reference_schedule(schedule):
    home = own_lines(schedule)
    reference = ref_stops(schedule).reindex(home.index).dropna()
    events = schedule.ev[~schedule.ev["last"] & schedule.ev.stop_id.isin(reference)]
    times = events.groupby(["line", "stop_id"]).dep.agg(lambda values: sorted(values.astype(int)))
    return {line: {"stop": schedule.stops.at[stop, "name"], "district": home[line],
                   "times": times.get((line, stop), [])} for line, stop in reference.items()}


def district_network(schedule, clusters, legs):
    home = own_lines(schedule)
    networks = {}
    for radius in (0, 150, 300, 500):
        names, graph = net.route_graph(schedule, radius)
        indices = np.flatnonzero(np.isin(names, home.index))
        district_graph = graph[indices][:, indices]
        networks[radius] = [row.indices.tolist() for row in district_graph]
    district_stops = clusters.index[clusters.district != ""]
    local_legs = legs[legs.from_node.isin(district_stops) | legs.to_node.isin(district_stops)]
    local_ids = np.union1d(local_legs.from_node, local_legs.to_node)
    return {"directions": names[indices].tolist(), "networks": networks,
             "points": {str(point): [clusters.at[point, "name"], clusters.at[point, "district"]] for point in local_ids},
             "legs": local_legs[["from_node", "to_node", "sec", "trips", "lines"]].to_numpy().tolist()}


def route_catalog():
    with psycopg.connect(dbname=MODEL_DB) as database:
        rows = database.execute("SELECT route_id, transport_type, route_short_name, route_long_name FROM lab.routes")
        kinds = {"bus": "А", "tram": "Тм", "trolley": "Тб"}
        return {route: [kinds.get(kind, "?"), number, title] for route, kind, number, title in rows}


def refresh_html(tasks=("1", "2", "3", "5", "6", "7")):
    """Обновляет только те разделы HTML, для которых пересчитаны данные."""
    sections = {"1": ("t1_problems", "t1_policies"), "2": ("t2_sizes", "t2_walk", "t2_transfers"),
                "5": ("t5_slack_long", "t5_pairs", "t5_links"), "6": ("t6_points_all",)}
    tables = {}
    for task in tasks:
        for name in sections.get(task, ()):
            records = pd.read_csv(TABLE_DIR / f"{name}.csv").to_json(orient="records", force_ascii=False)
            tables[name] = json.loads(records)
    fields = {}
    if "1" in tasks: fields.update(version=version(FEED), routes=route_catalog())
    if "3" in tasks: fields["schedule"] = reference_schedule(sched()[0])
    if "2" in tasks or "7" in tasks:
        schedule, clusters = sched()
        legs = net.stop_graph(schedule)
        if "2" in tasks: fields["graph"] = district_network(schedule, clusters, legs)
        if "7" in tasks: refresh_map(clusters, legs)
    if fields or tables: update_page("dashboard.html", fields, tables)


if __name__ == "__main__": refresh_html()
