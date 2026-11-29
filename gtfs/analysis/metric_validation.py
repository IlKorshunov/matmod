"""Контрольные расписания и проверки свойств для отчёта и тестов."""
import numpy as np
import pandas as pd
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


# ---------------------------------------------------------------- свойства показателей (задание 6)
def random_schedule(rng, n=None):
    return np.sort(rng.uniform(-600, 4200, n or rng.integers(3, 25)))


def property_checks(trials=2000, seed=0) -> pd.DataFrame:
    """Свойства проверяются на случайных расписаниях; результат — доля испытаний, где свойство выполнено."""
    rng, a, b = np.random.default_rng(seed), 0.0, 3600.0
    ok = {k: 0 for k in ["сдвиг", "порядок", "масштаб", "рейс_EW", "рейс_W90", "рейс_eta", "рейс_EJ", "аддитивность", "липшиц"]}
    worst_eta = (0.0, None)
    for _ in range(trials):
        t = random_schedule(rng)
        ew, eta, w90 = m.mean_wait(t, a, b), m.efficiency(t, a, b), m.wait_quantile(t, a, b)
        c = rng.uniform(-5000, 5000)
        ok["сдвиг"] += np.allclose([m.mean_wait(t + c, a + c, b + c), m.efficiency(t + c, a + c, b + c), m.wait_quantile(t + c, a + c, b + c)], [ew, eta, w90], equal_nan=True)
        ok["порядок"] += np.allclose([m.mean_wait(rng.permutation(t), a, b), m.efficiency(rng.permutation(t), a, b)], [ew, eta], equal_nan=True)
        ok["масштаб"] += np.allclose([m.mean_wait(2 * t, 2 * a, 2 * b, 2 * m.CAP), m.efficiency(2 * t, 2 * a, 2 * b)], [2 * ew, eta], equal_nan=True)
        extra = np.r_[t, rng.uniform(a, b)]                           # добавили один рейс
        ok["рейс_EW"] += m.mean_wait(extra, a, b) <= ew + 1e-9
        ok["рейс_W90"] += m.wait_quantile(extra, a, b) <= w90 + 1e-9
        eta2 = m.efficiency(extra, a, b)
        good = not (eta2 < eta - 1e-12)
        ok["рейс_eta"] += good
        if not good and eta - eta2 > worst_eta[0]:
            worst_eta = (eta - eta2, (np.round(t / 60, 1), round(extra[-1] / 60, 1), eta, eta2))
        d1, d2 = random_schedule(rng), random_schedule(rng, 30)
        fin = lambda x, y: m.connect(x, x + 600, y, y + 900, 300)[0]
        ok["рейс_EJ"] += m.mean_time(np.r_[d1, 1800.0], fin(np.r_[d1, 1800.0], np.r_[d2, rng.uniform(0, 4000)]), a, b) <= m.mean_time(d1, fin(d1, d2), a, b) + 1e-9
        mid = rng.uniform(600, 3000)
        ok["аддитивность"] += np.isclose(ew * (b - a), m.mean_wait(t, a, mid) * (mid - a) + m.mean_wait(t, mid, b) * (b - mid))
        ok["липшиц"] += abs(m.mean_wait(t + rng.uniform(-30, 30, len(t)), a, b) - ew) <= 60 + 1e-9
    rows = [
        ("сдвиг времени: показатели маршрута не меняются при t → t + c", "сдвиг"),
        ("порядок строк и идентификаторы: перестановка входа не меняет значение", "порядок"),
        ("масштаб: EW пропорционально единице времени, η безразмерен", "масштаб"),
        ("добавление рейса не увеличивает EW (M1)", "рейс_EW"),
        ("добавление рейса не увеличивает W90 (M3)", "рейс_W90"),
        ("добавление рейса не уменьшает η (M2)", "рейс_eta"),
        ("добавление рейса на любом плече не увеличивает EJ (T1)", "рейс_EJ"),
        ("аддитивность EW по окнам: интеграл по [a,b] = сумма интегралов по частям", "аддитивность"),
        ("устойчивость: шум ±30 с во временах меняет EW не более чем на 60 с", "липшиц"),
    ]
    out = pd.DataFrame([{"свойство": r, "выполнено, доля испытаний": ok[k] / trials} for r, k in rows])
    out.attrs["eta_counterexample"] = worst_eta[1]
    return out
