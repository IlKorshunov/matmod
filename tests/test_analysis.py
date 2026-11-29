"""Проверки на искусственных расписаниях и небольших фидах."""

import datetime as dt
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from gtfs.feed import clean
from gtfs.analysis import metrics as m
from gtfs.feed.gtfs_tools import Feed
from gtfs.analysis.metric_validation import (
    MIN,
    ROUTE_CASES,
    STOP_CASES,
    TRANSFER_CASES,
    every,
    property_checks,
    route_values,
    stop_values,
    transfer_values,
)

ROOT = Path(__file__).resolve().parents[1]


def close(got, want, tol=0.006):
    return all((np.isnan(w) and np.isnan(g)) or abs(g - w) <= tol for g, w in zip(got, want))


def table(cols, *rows):
    return pd.DataFrame(list(rows), columns=cols.split(","), dtype=str)


def mini_feed() -> dict:
    """Мини-фид с теми же болезнями, что и настоящий: сломанный end_date, frequencies-аннотация, рейс без
    stop_times, полный дубль рейса, исключение календаря, рейс после полуночи."""
    week = ["1"] * 5 + ["0", "0"]
    raw = {
        "routes": table("route_id,route_short_name,route_type", ("R", "7", "3")),
        "stops": table("stop_id,stop_name,stop_lat,stop_lon", ("a", "Парк ", "59.9", "30.3"), ("b", "ПАРК", "59.9", "30.3"), ("c", "Мост", "59.91", "30.31")),
        "calendar": table("service_id," + ",".join(clean.DAYS) + ",start_date,end_date", ("WD", *week, "20261101", "20191230"), ("NEW", *week, "20261120", "20191230")),
        "calendar_dates": table("service_id,date,exception_type", ("WD", "20261104", "2")),
        "trips": table("route_id,service_id,trip_id,direction_id", ("R", "WD", "t1", "0"), ("R", "WD", "t2", "0"), ("R", "WD", "t2dup", "0"),
                       ("R", "WD", "ghost", "1"), ("R", "WD", "night", "0"), ("R", "NEW", "future", "0")),
        "frequencies": table("trip_id,start_time,end_time,headway_secs", ("t1", "06:00:00", "10:00:00", "600"), ("t2", "06:00:00", "10:00:00", "600")),
    }
    st = []
    for trip, start in [("t1", "07:00"), ("t2", "07:10"), ("t2dup", "07:10"), ("night", "24:30"), ("future", "08:00")]:
        h, mm = map(int, start.split(":"))
        st += [(trip, f"{h:02d}:{mm + 4 * k:02d}:00", f"{h:02d}:{mm + 4 * k:02d}:00", s, str(k)) for k, s in enumerate("abc")]
    raw["stop_times"] = table("trip_id,arrival_time,departure_time,stop_id,stop_sequence", *st[::-1])   # нарочно в обратном порядке
    return clean.prepare(raw)


class AnalysisTests(unittest.TestCase):
    def test_synthetic(self):
        for name, t, want in ROUTE_CASES:
            assert close(route_values(t), want), (name, route_values(t), want)
        for name, shift, want in STOP_CASES:
            assert close(stop_values(shift), want), (name, stop_values(shift), want)
        for slack, want in TRANSFER_CASES:
            assert close(transfer_values(slack), want), (slack, transfer_values(slack), want)
        # меняющийся план: 5 мин полчаса, потом 15 мин — «сырой» КПД < 1, нормированный на план = 1
        t, plan = np.r_[every(5, 0, 30), every(15, 30, 121)] * MIN, np.r_[[5.0] * 7, [15.0] * 6] * MIN
        assert m.efficiency(t, 0, 5400) < 0.8 and abs(m.efficiency(t, 0, 5400, plan) - 1) < 1e-9

    def test_properties(self):
        p = property_checks(300).set_index("свойство")["выполнено, доля испытаний"]
        assert (p.drop(index=[i for i in p.index if "η (M2)" in i]) == 1).all(), p
        assert p[[i for i in p.index if "η (M2)" in i][0]] < 1                # контрпример существует
        reg = np.arange(0, 3601, 600.0)                                          # минимальный контрпример: ровные 10 мин + рейс
        assert m.efficiency(reg, 0, 3600) == 1 and m.efficiency(np.r_[reg, 900.0], 0, 3600) < 1
        assert m.mean_wait(np.r_[reg, 900.0], 0, 3600) < m.mean_wait(reg, 0, 3600)

    def test_clean(self):
        raw, mon = mini_feed(), dt.date(2026, 11, 16)
        p = clean.problems(raw).set_index("код").затронуто
        assert p["P7d"] == 0
        assert p["P1"] == 2 and p["P4"] == 1 and p["P5"] == 1 and p["P12"] == 1 and p["P3"] == 2 and p["P6a"] == 1
        assert p["P3a"] == 3 + 2 * 24                                 # 3 рейса без frequencies + 2 шаблона по 24 повтора
        assert len(clean.clean(raw, mon, "strict").trips) == 0        # буквальное чтение: ничего не ходит
        S = clean.clean(raw, mon)
        assert sorted(S.trips.index) == ["night", "t1", "t2"]         # дубль, «призрак» и будущая версия отброшены
        assert len(clean.clean(raw, mon, dedupe=False).trips) == 4
        assert "future" in clean.clean(raw, mon, "pattern").trips.index
        assert len(clean.clean(raw, dt.date(2026, 11, 4)).trips) == 0  # исключение календаря
        assert len(clean.clean(raw, dt.date(2026, 11, 21)).trips) == 0  # суббота
        assert S.ev.dep.max() == 24 * 3600 + 38 * 60 and list(S.ev.seq[:3]) == [0, 1, 2]
        assert S.stops.name["a"] == S.stops.name["b"] == "ПАРК" and S.trips.plan["t1"] == 600
        assert list(S.at("А7/0", "a").dep) == [25200.0, 25800.0, 88200.0] and S.at("А7/0", "c").empty


    def test_against_starter(self):
        """На учебном фиде строгая политика должна совпасть со стартовым загрузчиком (он читает фид буквально)."""
        path = ROOT / "data" / "sample_feed.zip"
        raw, feed = clean.load(path), Feed(path, expand_frequencies=False)
        for day in ["2026-11-16", "2026-11-04", "2026-11-21"]:
            S = clean.clean(raw, dt.date.fromisoformat(day), "strict", dedupe=False)
            for stop in feed.stops:
                mine = sorted(S.ev[(S.ev.stop_id == stop) & ~S.ev["last"]].dep)
                assert mine == sorted(d.time for d in feed.departures(stop, dt.date.fromisoformat(day))), (day, stop)
