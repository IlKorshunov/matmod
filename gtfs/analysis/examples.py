"""Искусственные расписания для примеров из задания 3."""
import numpy as np
from . import metrics as m

MIN = 60.0

def every(h, t0=0, t1=181):
    """Создать отправления через h минут на полуинтервале [t0, t1)."""
    return np.arange(t0, t1, h, dtype=float)

ROUTE_CASES = [
    ("ровно каждые 10 мин", every(10), (5.0, 1.0, 9.0)),
    ("парами: интервалы 1 и 19 мин", np.sort(np.r_[every(20), every(20) + 1]), (9.05, 0.552, 17.0)),
    ("каждые 5 мин с провалом 30 мин", np.r_[every(5, 0, 16), every(5, 45)], (8.75, 0.490, 24.0)),
    ("ровно каждые 12 мин", every(12), (6.0, 1.0, 10.8)),
    ("один рейс на 30-й минуте", np.array([30.0]), (37.5, np.nan, 60.0)),
    ("пустое расписание", np.array([]), (60.0, np.nan, 60.0)),
    ("два рейса в одну минуту, затем через 30", np.array([30.0, 30.0, 60.0]), (15.0, 0.5, 27.0)),
]
STOP_CASES = [
    ("сдвиг 5 мин (идеальное чередование)", 5, (2.5, 1.0)),
    ("сдвиг 1 мин («паровозик»)", 1, (4.1, 0.610)),
    ("сдвиг 0 (приходят одновременно)", 0, (5.0, 0.5)),
]
TRANSFER_CASES = [(3, (30.0, 2.0, 0.6)), (5, (30.0, 0.0, 1.0)), (7, (40.0, 8.0, -0.6))]


def route_values(t, a=0.0, b=60.0):
    t = np.asarray(t) * MIN
    return m.mean_wait(t, a * MIN, b * MIN) / MIN, m.efficiency(t, a * MIN, b * MIN), m.wait_quantile(t, a * MIN, b * MIN) / MIN


def stop_values(shift):
    t = np.sort(np.r_[every(10), every(10) + shift])
    return route_values(t)[:2]


def transfer_values(slack):
    d1 = every(10) * MIN
    a1, d2 = d1 + 8 * MIN, (every(10, 0, 300) + 13) * MIN
    fin, wait = m.connect(d1, a1, d2, d2 + 12 * MIN, slack * MIN)
    return m.mean_time(d1, fin, 0, 3600) / MIN, wait[0] / MIN, m.sync_index(d1, a1, d2, d2 + 12 * MIN, slack * MIN, 0, 3600)
