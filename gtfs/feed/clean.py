"""Загрузка GTFS и построение расписания на выбранную дату."""
from __future__ import annotations

import datetime as dt
import hashlib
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
    keep = [c for c in ["trip_id", "stop_id", "seq", "arr", "dep"] if c in st]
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
