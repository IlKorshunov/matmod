"""Build the self-contained, offline GTFS explorer from the pinned feed and results."""
from __future__ import annotations

import json
import re

import numpy as np
import pandas as pd

from gtfs.feed import clean
from gtfs.analysis import net
from gtfs.experiments.schedule import own_lines, raw_feed, ref_stops, sched
from gtfs.paths import FEED, RES, SOURCE

from .html import embedded_json


def records(frame):
    return json.loads(frame.to_json(orient="records", force_ascii=False))


def load_results(*names):
    return {name: records(pd.read_csv(RES / f"{name}.csv")) for name in names}


def route_catalog(raw):
    routes = raw["routes"]
    modes = routes.get("transport_type", routes.route_type).map(clean.KIND).fillna("?")
    return {
        str(route_id): [kind, str(number), str(name)]
        for route_id, kind, number, name in zip(
            routes.route_id, modes, routes.route_short_name, routes.route_long_name
        )
    }


def route_memberships(raw):
    trips = raw["trips"]
    return {
        "service_id": trips.groupby("service_id").route_id.agg(lambda r: tuple(sorted(set(r)))),
        "stop_id": (
            raw["stop_times"][["stop_id", "trip_id"]]
            .drop_duplicates()
            .merge(trips[["trip_id", "route_id"]], on="trip_id")[["stop_id", "route_id"]]
            .drop_duplicates()
            .groupby("stop_id").route_id.agg(lambda r: tuple(sorted(set(r))))
        ),
    }


def issue_groups(key, rows, trip_routes, memberships):
    """Count each affected object once per filter, even if served by several routes."""
    if rows.empty:
        return []
    if key is None:
        return [[[], int(len(rows)), records(rows.head(3))]]
    if key in {"trip_id", "route_id"}:
        route = rows.trip_id.map(trip_routes) if key == "trip_id" else rows.route_id
        tagged = rows.assign(_route=route.fillna(""))
        groups = []
        for route_id, frame in tagged.groupby("_route", sort=True):
            count = frame["count"].sum() if "count" in frame else len(frame)
            groups.append([[route_id] if route_id else [], int(count), records(frame.drop(columns="_route").head(3))])
        return groups

    route_sets = rows[key].map(memberships[key]).apply(lambda x: x if isinstance(x, tuple) else ())
    groups = []
    for routes, frame in rows.groupby(route_sets, sort=True):
        groups.append([routes, len(frame), records(frame.head(3))])
    return groups


def audit_data(raw):
    explanations = json.loads((SOURCE / "audit.json").read_text(encoding="utf-8"))
    trip_routes = raw["trips"].set_index("trip_id").route_id
    memberships = route_memberships(raw)
    checks = []
    for summary, key, rows in clean.problem_details(raw):
        code = summary["код"]
        groups = issue_groups(key, rows, trip_routes, memberships)
        total = summary["затронуто"]
        if sum(group[1] for group in groups) != total:
            raise ValueError(f"{code}: сумма по группам отличается от сводки")
        checks.append({
            "code": code,
            "title": summary["проблема"],
            "total": total,
            "unit": summary["единицы"],
            "global": key is None,
            "grouped": key in memberships,
            "fields": list(rows.columns),
            "groups": groups,
            "notes": explanations[code],
        })
    return checks


def schedule_data(schedule):
    own = own_lines(schedule)
    reference = ref_stops(schedule).reindex(own.index)
    events = schedule.ev[
        ~schedule.ev["last"] & schedule.ev.line.isin(own.index) & schedule.ev.stop_id.isin(reference)
    ]
    times = events.groupby(["line", "stop_id"]).dep.agg(lambda v: sorted(v.astype(int)))
    return {
        direction: {
            "stop": schedule.stops.name[stop],
            "district": own[direction],
            "times": times.get((direction, stop), []),
        }
        for direction, stop in reference.dropna().items()
    }


def graph_data(schedule, clusters):
    directions = own_lines(schedule)
    networks = {}
    for radius in (0, 150, 300, 500):
        names, graph = net.route_graph(schedule, radius)
        idx = np.flatnonzero(np.isin(names, directions.index))
        network = graph[idx][:, idx]
        networks[radius] = [network[i].indices.tolist() for i in range(len(idx))]

    coords = clusters[["name", "district"]]
    own_points = coords[coords.district != ""]
    legs = net.stop_graph(schedule)
    legs = legs[legs.u.isin(own_points.index) | legs.v.isin(own_points.index)]
    point_ids = np.union1d(legs.u, legs.v)
    return {
        "directions": list(names[idx]),
        "networks": networks,
        "points": {str(i): [str(clusters.at[i, "name"]), str(clusters.at[i, "district"])] for i in point_ids},
        "legs": legs[["u", "v", "sec", "trips", "lines"]].to_numpy().tolist(),
    }


def main():
    schedule, clusters = sched()
    raw = raw_feed()
    payload = {
        "version": clean.version(FEED),
        "routes": route_catalog(raw),
        "audit": audit_data(raw),
        "schedule": schedule_data(schedule),
        "graph": graph_data(schedule, clusters),
        "results": load_results("t1_policies", "t2_sizes", "t2_walk", "t2_transfers",
                                "t6_points_all", "t5_slack_long", "t5_pairs", "t5_links"),
    }
    data = embedded_json(payload)
    template = (SOURCE / "index.html").read_text(encoding="utf-8")
    parts = {
        "CSS": (SOURCE / "style.css").read_text(encoding="utf-8"),
        "DATA": data,
        "JS": (SOURCE / "app.js").read_text(encoding="utf-8"),
    }
    site = re.sub(r"__(CSS|DATA|JS)__", lambda match: parts[match[1]], template)
    RES.mkdir(exist_ok=True)
    output = RES / "dashboard.html"
    output.write_text(site, encoding="utf-8")
    print(f"{output}: {len(payload['audit'])} проверок, {len(payload['schedule'])} направлений")


if __name__ == "__main__":
    main()
