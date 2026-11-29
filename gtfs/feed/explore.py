"""Быстрый просмотр фида и расписания одной остановки.

Примеры:
    python explore.py data/sample_feed.zip --info
    python explore.py data/sample_feed.zip --find "Центр"
    python explore.py data/sample_feed.zip --stop S2 --date 2026-11-16
    python explore.py data/sample_feed.zip --stop S2 --date 2026-11-16 --csv out/S2.csv
    python explore.py data/sample_feed.zip --stop S4 --date 2026-11-16 --no-expand-frequencies
"""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

from .gtfs_tools import Feed, format_time, gaps


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("feed", help="путь к GTFS: zip-архив или распакованная папка")
    p.add_argument("--info", action="store_true", help="общая информация о фиде")
    p.add_argument("--find", help="поиск остановок по части названия")
    p.add_argument("--stop", help="stop_id остановки")
    p.add_argument("--date", help="дата обслуживания ГГГГ-ММ-ДД")
    p.add_argument("--csv", type=Path, help="сохранить отправления в CSV")
    p.add_argument("--no-expand-frequencies", action="store_true",
                   help="не размножать рейсы по frequencies.txt")
    a = p.parse_args()

    feed = Feed(a.feed, expand_frequencies=not a.no_expand_frequencies)
    if a.info:
        print(f"Остановок: {len(feed.stops)}, маршрутов: {len(feed.routes)}, рейсов: {len(feed.trips)}")
        print(f"Даты календаря: {feed.date_range()}")
        print(f"Рейсов с frequencies.txt: {len(feed.frequencies)}")
    if a.find:
        for s in feed.find_stops(a.find)[:50]:
            print(f"{s['stop_id']:>12}  {s.get('stop_name', '')}  ({s.get('stop_lat')}, {s.get('stop_lon')})")
    if a.stop:
        if not a.date:
            p.error("для --stop нужна --date")
        deps = feed.departures(a.stop, feed.parse_date(a.date))
        name = feed.stops.get(a.stop, {}).get("stop_name", a.stop)
        print(f"\n{name}: {len(deps)} отправлений за {a.date}")
        by_route = defaultdict(list)
        for d in deps:
            by_route[(d.route_name, d.direction_id)].append(d.time)
        for (route, direction), times in sorted(by_route.items()):
            g = gaps(times)
            gap_text = f"интервалы {min(g)/60:.1f}–{max(g)/60:.1f} мин" if g else "один рейс"
            print(f"  {route:>6} dir={direction or '-'}: {len(times)} рейсов, "
                  f"{format_time(times[0])}–{format_time(times[-1])}, {gap_text}")
        if a.csv:
            a.csv.parent.mkdir(parents=True, exist_ok=True)
            with a.csv.open("w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["time", "time_hms", "route", "direction_id", "headsign", "trip_id"])
                for d in deps:
                    w.writerow([d.time, format_time(d.time), d.route_name, d.direction_id, d.headsign, d.trip_id])
            print(f"Сохранено: {a.csv}")


if __name__ == "__main__":
    main()
