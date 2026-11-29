"""Собирает маленький вымышленный фид data/sample_feed.zip для отладки кода.

Два маршрута с общим участком S2–S3, неравномерные интервалы, рейс после полуночи,
маршрут по frequencies.txt и исключение в календаре. Город и названия вымышленные.
"""
import random
import zipfile

from gtfs.paths import DATA

from .gtfs_tools import format_time


OUT = DATA / "sample_feed.zip"


def main():
    rng = random.Random(1)
    files = {}
    files["agency.txt"] = "agency_id,agency_name,agency_url,agency_timezone\nA,Учебный перевозчик,https://example.org,Europe/Moscow\n"
    files["stops.txt"] = "stop_id,stop_name,stop_lat,stop_lon\n" + "".join(
        f"S{i},{name},{60.0 + i * 0.004:.4f},{30.0 + i * 0.006:.4f}\n"
        for i, name in enumerate(["Вокзал", "Центр", "Рынок", "Парк", "Посёлок", "Завод"], start=1)
    )
    files["routes.txt"] = ("route_id,agency_id,route_short_name,route_long_name,route_type\n"
                           "R1,A,1,Вокзал — Парк,3\nR2,A,2,Центр — Завод,3\nR3,A,3,Рынок — Посёлок,0\n")
    files["calendar.txt"] = ("service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
                             "WD,1,1,1,1,1,0,0,20261101,20261231\nWE,0,0,0,0,0,1,1,20261101,20261231\n")
    files["calendar_dates.txt"] = "service_id,date,exception_type\nWD,20261104,2\nWE,20261104,1\n"
    trips, times = ["route_id,service_id,trip_id,trip_headsign,direction_id"], ["trip_id,arrival_time,departure_time,stop_id,stop_sequence"]

    def add_trip(route, service, tid, headsign, start, stops, run=180):
        trips.append(f"{route},{service},{tid},{headsign},0")
        t = start
        for seq, stop in enumerate(stops, start=1):
            time = format_time(t)
            times.append(f"{tid},{time},{time},{stop},{seq}")
            t += run + rng.randint(-20, 40)

    n = 0
    for service, base_gap in (("WD", 600), ("WE", 900)):
        t = 6 * 3600
        while t < 24 * 3600 + 1800:          # последние рейсы после полуночи
            n += 1
            add_trip("R1", service, f"R1_{n}", "Парк", t, ["S1", "S2", "S3", "S4"])
            t += base_gap + rng.choice([-240, -120, 0, 0, 120, 300])
        t = 6 * 3600 + 300
        while t < 23 * 3600:
            n += 1
            add_trip("R2", service, f"R2_{n}", "Завод", t, ["S2", "S3", "S6"])
            t += 2 * base_gap + rng.choice([-300, 0, 0, 420])
    # Маршрут 3 задан шаблонным рейсом и frequencies.txt.
    add_trip("R3", "WD", "R3_tpl", "Посёлок", 7 * 3600, ["S3", "S4", "S5"], run=240)
    files["frequencies.txt"] = ("trip_id,start_time,end_time,headway_secs\n"
                                "R3_tpl,07:00:00,10:00:00,480\nR3_tpl,10:00:00,20:00:00,1200\n")
    files["trips.txt"] = "\n".join(trips) + "\n"
    files["stop_times.txt"] = "\n".join(times) + "\n"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    print(f"Сохранено: {OUT}")


if __name__ == "__main__":
    main()
