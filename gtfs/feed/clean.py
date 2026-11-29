"""Задание 1. Загрузка фида, перезапускаемые проверки качества и очистка отдельным шагом.
    python clean.py data/ru-spb-feed.zip        # версия фида, размеры таблиц, таблица проблем

Исходный архив не редактируется: load() читает его как есть, problems() считает затронутые
записи, clean() строит расписание одних суток обслуживания по явно выбранной политике.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from gtfs.paths import OUT

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
KIND = {"bus": "А", "trolley": "Тб", "tram": "Тм", "3": "А", "11": "Тб", "0": "Тм"}
TABLES = ["agency", "routes", "trips", "stop_times", "stops", "calendar", "calendar_dates", "frequencies", "transfers"]


def secs(col: pd.Series) -> pd.Series:
    """'25:07:30' -> 90450.0; пустая строка -> NaN. Часы не обрезаются по 24."""
    p = col.where(col != "").str.split(":", expand=True).astype(float)
    return p[0] * 3600 + p[1] * 60 + p[2]


def load(path) -> dict[str, pd.DataFrame]:
    """Таблицы фида без исправлений (все поля — строки). В stop_times время переведено в секунды (seq, arr, dep)."""
    path = Path(path)
    cache = OUT / (path.stem + ".pkl")
    if cache.exists() and cache.stat().st_mtime > path.stat().st_mtime:
        return pd.read_pickle(cache)
    with zipfile.ZipFile(path) as z:
        names = {Path(n).stem: n for n in z.namelist()}
        raw = {t: pd.read_csv(z.open(names[t]), dtype=str, keep_default_na=False, encoding="utf-8-sig") for t in TABLES if t in names}
    raw = prepare(raw)
    cache.parent.mkdir(exist_ok=True)
    pd.to_pickle(raw, cache)
    return raw


def prepare(raw: dict) -> dict:
    """Числовые seq, arr, dep и порядок (рейс, stop_sequence) в stop_times — так велит спецификация, это не исправление."""
    st = raw["stop_times"]
    if "seq" not in st:                                            # повторный вызов (уже разобранная таблица) только пересортирует
        st["seq"], st["arr"], st["dep"] = st.stop_sequence.astype(int), secs(st.arrival_time), secs(st.departure_time)
        if "shape_dist_traveled" in st:
            st["km"] = pd.to_numeric(st.shape_dist_traveled, errors="coerce")
        raw["file_order_ok"] = bool((st.trip_id.ne(st.trip_id.shift()) | (st.seq.diff() > 0)).all()) 
    keep = [c for c in ["trip_id", "stop_id", "seq", "arr", "dep", "km"] if c in st]
    raw["stop_times"] = st[keep].sort_values(["trip_id", "seq"], kind="stable", ignore_index=True)   # строковые копии не храним: память
    return raw


def version(path) -> dict:
    path = Path(path)
    return {"файл": path.name, "размер, байт": path.stat().st_size,
            "SHA-256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "собран (дата файлов в архиве)": "%04d-%02d-%02d" % max(i.date_time[:3] for i in zipfile.ZipFile(path).infolist())}


# ---------------------------------------------------------------- календарь и политики
def active_services(raw, day: dt.date, calendar: str = "open_end") -> set[str]:
    """Сервисы, действующие в дату day.

    strict   — буквально по спецификации: start_date <= day <= end_date и день недели;
    open_end — end_date игнорируется (в фиде он сломан), start_date соблюдается;
    pattern  — обе даты игнорируются, остаётся только недельный шаблон.
    Исключения calendar_dates.txt применяются во всех трёх политиках.
    """
    cal, key = raw["calendar"], day.strftime("%Y%m%d")
    ok = cal[DAYS[day.weekday()]] == "1"
    if calendar != "pattern":
        ok &= cal.start_date <= key
    if calendar == "strict":
        ok &= key <= cal.end_date
    on = set(cal.service_id[ok])
    if "calendar_dates" in raw:
        x = raw["calendar_dates"]
        x = x[x.date == key]
        on = (on | set(x.service_id[x.exception_type == "1"])) - set(x.service_id[x.exception_type == "2"])
    return on


def trip_table(raw) -> pd.DataFrame:
    """По строке на рейс со stop_times: конечные, время начала и конца, подпись для поиска дублей."""
    g = raw["stop_times"].groupby("trip_id", sort=False)
    t = g.agg(s0=("stop_id", "first"), s1=("stop_id", "last"), t0=("dep", "first"), t1=("arr", "last"),
              n=("seq", "size"), chk=("dep", "sum"))
    t = raw["trips"].set_index("trip_id").join(t, how="inner")
    if "frequencies" in raw:
        f = raw["frequencies"].drop_duplicates("trip_id").set_index("trip_id")
        t["plan"] = f.headway_secs.astype(float)
        t["f0"], t["f1"] = secs(f.start_time), secs(f.end_time)
    else:
        t["plan"] = t["f0"] = t["f1"] = np.nan
    r = raw["routes"].set_index("route_id")
    kind = (r["transport_type"] if "transport_type" in r else r.route_type).map(KIND).fillna("?")
    t["line"] = (kind + r.route_short_name).reindex(t.route_id).values + "/" + t.get("direction_id", "0")
    return t


DUP_KEY = ["route_id", "direction_id", "s0", "s1", "t0", "t1", "n", "chk"]


@dataclass
class Sched:
    """Очищенное расписание одних суток обслуживания."""
    day: dt.date
    ev: pd.DataFrame       # события: trip_id, line, stop_id, seq, arr, dep (секунды от начала суток обслуживания)
    trips: pd.DataFrame    # индекс trip_id: route_id, direction_id, line, t0, plan (плановый интервал из frequencies)
    stops: pd.DataFrame    # индекс stop_id: name, lat, lon

    def at(self, line: str, stop_id: str) -> pd.DataFrame:
        """Отправления направления line с остановки (без прибытий на конечную), по времени."""
        e = self.ev[(self.ev.line == line) & (self.ev.stop_id == stop_id) & ~self.ev["last"]]
        return e.sort_values("dep")


def clean(raw, day: dt.date, calendar: str = "open_end", dedupe: bool = True) -> Sched:
    """Расписание суток day. Что делается и почему — см. таблицу проблем в отчёте:
    календарь по политике `calendar`; frequencies.txt не размножает рейсы, а даёт плановый интервал;
    рейсы без stop_times отброшены; полные дубли рейсов склеены; названия остановок нормализованы."""
    t = trip_table(raw)                                    # inner join: рейсы без stop_times отпадают
    t = t[t.service_id.isin(active_services(raw, day, calendar))]
    if dedupe:
        t = t[~t.duplicated(DUP_KEY)]
    ev = raw["stop_times"][["trip_id", "stop_id", "seq", "arr", "dep"]]
    ev = ev[ev.trip_id.isin(t.index)].copy()
    ev["arr"], ev["dep"] = ev.arr.fillna(ev.dep), ev.dep.fillna(ev.arr)
    ev = ev.dropna(subset=["dep"])
    ev["line"] = t.line.reindex(ev.trip_id).values
    ev["last"] = ev.trip_id.ne(ev.trip_id.shift(-1)).values
    s = raw["stops"].set_index("stop_id")
    stops = pd.DataFrame({"name": s.stop_name.str.strip().str.upper().str.replace(r"\s+", " ", regex=True),
                          "lat": s.stop_lat.astype(float), "lon": s.stop_lon.astype(float)})
    return Sched(day, ev.reset_index(drop=True), t[["route_id", "direction_id", "line", "t0", "plan"]], stops)


def _frequency_starts(frequencies):
    """Генерирует старты для каждой записи с плановым интервалом."""
    return (np.arange(a, b, h) for a, b, h in zip(frequencies.f0, frequencies.f1, frequencies.plan))


def expanded_starts(t: pd.DataFrame) -> np.ndarray:
    """Времена начала рейсов, если понимать frequencies.txt буквально (рейс — шаблон, повторяется с headway)."""
    f = t.dropna(subset=["plan"])
    return np.concatenate([t.t0[t.plan.isna()].values, *_frequency_starts(f)])


# ---------------------------------------------------------------- проверки качества
def problem_details(raw):
    """Проверки фида и затронутые записи. Ключ указывает, как связать их с маршрутом."""
    cal, trips, routes, stops, st = (raw[k] for k in ["calendar", "trips", "routes", "stops", "stop_times"])
    t = trip_table(raw).reset_index()
    if "direction_id" not in t:
        t["direction_id"] = "0"

    def finding(code, name, unit, key, rows):
        count = rows["count"].sum() if "count" in rows else len(rows)
        return {"код": code, "проблема": name, "затронуто": int(count), "единицы": unit}, key, rows

    failed = cal.loc[cal.end_date < cal.start_date, ["service_id", "start_date", "end_date"]]
    yield finding("P1", "Дата окончания раньше даты начала", f"сервисов из {len(cal)}", "service_id", failed)
    if "calendar_dates" in raw:
        cd = raw["calendar_dates"]
        start = cd.service_id.map(cal.set_index("service_id").start_date)
        mask = cd.date < start
        rows = cd.loc[mask].assign(start_date=start[mask])
        yield finding("P2", "Исключение в календаре до начала сервиса", f"строк из {len(cd)}", "service_id", rows)

    f = t.dropna(subset=["plan"])
    freq = f[["trip_id", "t0", "f0", "f1", "plan"]]
    inside = freq.loc[(f.t0 >= f.f0) & (f.t0 < f.f1)]
    yield finding("P3", "Явный рейс стартует в окне frequencies", f"рейсов из {len(f)} с frequencies", "trip_id", inside)
    multiplicity = [len(starts) for starts in _frequency_starts(f)]
    expanded = pd.concat([freq.assign(count=multiplicity), t.loc[t.plan.isna(), ["trip_id", "t0"]].assign(count=1)],
                         ignore_index=True)
    yield finding("P3a", "Число рейсов при буквальном размножении", f"рейсов вместо {len(t)}", "trip_id", expanded)
    missing = trips.loc[~trips.trip_id.isin(t.trip_id), ["trip_id", "service_id"]]
    yield finding("P4", "У рейса отсутствуют времена на остановках", f"рейсов из {len(trips)}", "trip_id", missing)
    duplicates = t.loc[t.duplicated(DUP_KEY + ["service_id"]), ["trip_id", "service_id", "s0", "s1", "t0", "t1", "n", "chk"]]
    yield finding("P5", "Совпадение подписи рейса в одном сервисе", "лишних рейсов", "trip_id", duplicates)

    same = st.trip_id.eq(st.trip_id.shift())
    run = (st.arr - st.dep.shift()).where(same)
    cols = ["trip_id", "stop_id", "seq", "arr", "dep"]

    def legs(mask):
        return st.loc[mask, cols].assign(prev_stop_id=st.stop_id.shift()[mask], prev_dep=st.dep.shift()[mask], run_sec=run[mask])

    yield finding("P6", "Отрицательное время на перегоне", "перегонов", "trip_id", legs(run < 0))
    file_order = pd.DataFrame({"file": ["stop_times.txt"] * int(not raw["file_order_ok"])})
    yield finding("P6a", "Порядок строк внутри блоков рейса", "признак 0/1", None, file_order)
    yield finding("P7", "Отправление указано с точностью до минуты", f"строк из {len(st)}", "trip_id", st.loc[st.dep % 60 == 0, cols])
    yield finding("P7a", "Перегон дольше 30 минут", "перегонов", "trip_id", legs(run > 1800))
    dwell = st.dep - st.arr
    yield finding("P7b", "На первой остановке прибытие раньше отправления", "рейсов", "trip_id",
                  st.assign(dwell_sec=dwell).loc[(dwell > 0) & ~same, [*cols, "dwell_sec"]])
    yield finding("P7d", "Стоянка дольше 10 минут после первой остановки", "строк", "trip_id",
                  st.assign(dwell_sec=dwell).loc[(dwell > 600) & same, [*cols, "dwell_sec"]])
    if "km" in st:
        distance = st.km.diff().where(same)
        speed = distance / (run / 3600)
        mask = speed > 90
        yield finding("P7c", "Расчётная скорость на перегоне выше 90 км/ч", "перегонов", "trip_id",
                      legs(mask).assign(distance_km=distance[mask], speed_kmh=speed[mask].astype(object).replace(np.inf, "∞")))

    nd = t.groupby("route_id").direction_id.nunique()
    yield finding("P8", "В фиде есть только одно направление маршрута", f"маршрутов из {len(nd)}", "route_id",
                  nd[nd == 1].rename("directions").reset_index())
    names = stops.set_index("stop_id").stop_name.str.strip()
    ends = t.drop_duplicates(["route_id", "direction_id"]).assign(a=lambda d: d.s0.map(names), b=lambda d: d.s1.map(names))
    e = ends.pivot(index="route_id", columns="direction_id", values=["a", "b"]).dropna()
    if {("b", "0"), ("a", "1")} <= set(e.columns):
        compare = pd.DataFrame({"end_0": e[("b", "0")], "start_1": e[("a", "1")]})
        yield finding("P8a", "Разные названия конечной 0 и начальной 1", f"маршрутов из {len(e)}", "route_id",
                      compare.loc[compare.end_0 != compare.start_1].reset_index())
    name = stops.stop_name
    mask = (name != name.str.strip()) | (name != name.str.upper())
    yield finding("P9", "Регистр или пробелы по краям названия", f"остановок из {len(stops)}", "stop_id",
                  stops.loc[mask, ["stop_id", "stop_name"]].assign(normalized=name[mask].str.strip().str.upper()))
    coincident = stops.loc[stops.duplicated(["stop_lat", "stop_lon"]), ["stop_id", "stop_name", "stop_lat", "stop_lon"]]
    yield finding("P9a", "Дополнительные stop_id в тех же координатах", "остановок", "stop_id", coincident)
    if "transport_type" in routes:
        mask = (routes.transport_type == "trolley") & (routes.route_type == "3")
        yield finding("P10", "Троллейбус обозначен автобусом в route_type", "маршрутов", "route_id",
                      routes.loc[mask, ["route_id", "route_short_name", "route_type", "transport_type"]])
    repeated = routes.loc[routes.route_short_name.duplicated(keep=False), ["route_id", "route_short_name", "route_type"]]
    yield finding("P10a", "Отображаемый номер встречается у нескольких маршрутов", f"маршрутов из {len(routes)}", "route_id", repeated)
    agency = raw.get("agency", pd.DataFrame(columns=["agency_id", "agency_name"]))
    yield finding("P11", "Признак сбитой кодировки в имени перевозчика", "строк agency.txt", None,
                  agency.loc[agency.agency_name.str.contains("Ð", na=False), ["agency_name"]])
    yield finding("P12", "На конечной указано прибытие в 24:00 или позже", "рейсов", "trip_id",
                  t.loc[t.t1 >= 86400, ["trip_id", "s1", "t0", "t1"]])


def problems(raw) -> pd.DataFrame:
    """Сводка проверок, используемая в отчёте и интерактивной панели."""
    return pd.DataFrame(summary for summary, _, _ in problem_details(raw))


def main():
    feed = sys.argv[1] if len(sys.argv) > 1 else "data/ru-spb-feed.zip"
    for k, v in version(feed).items():
        print(f"{k}: {v}")
    raw = load(feed)
    print({k: len(v) for k, v in raw.items() if isinstance(v, pd.DataFrame)})
    print(problems(raw).to_string(index=False))
