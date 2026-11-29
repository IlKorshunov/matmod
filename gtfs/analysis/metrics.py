"""Показатели качества расписания.
Единая модель. Расписание для пассажира — набор вариантов (dep_i, arr_i).
Для ожидания на остановке arr_i = dep_i. Пассажир появляется в случайный
момент t ~ U[a, b] и выбирает вариант с наименьшим прибытием среди dep_i >= t. Его затраты
J(t) = arr(t) - t. 
"""
from __future__ import annotations
import numpy as np
from numpy.typing import NDArray
CAP = 3600.0 

def pareto(dep, arr):
    """Плохие варианты: выехал позже — приехал позже. dep - время, когда мы выезжаем с остановки, arr - когда прибыли на конечную.
    Возвращает dep, arr, номера исходных вариантов. """
    dep, arr = np.asarray(dep, float), np.asarray(arr, float)
    if len(dep) == 0: return dep, arr, np.array([], dtype=int) 
    order = np.lexsort((arr, dep))
    dep, arr = dep[order], arr[order]
    best = np.minimum.accumulate(arr[::-1])[::-1] 
    keep = np.append(best[:-1] < best[1:], True) # Оставляем рейс, если он привозит раньше следующего. 
    return dep[keep], arr[keep], order[keep]


def saw(dep: NDArray[np.float64], arr: NDArray[np.float64], a: float, b: float) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.intp]]:
    """Разбивает окно [a, b] на интервалы выбора одного варианта поездки.
    Returns:
        tau: минимальное полное время поездки (ожидание + путь) на каждом интервале; inf при отсутствии рейса.
        delta: длительности интервалов прихода пассажиров на один и тот же рейс (попадание в одну и ту же пилу.)
        idx: индексы выбранных вариантов в исходных массивах; -1 при отсутствии рейса.
    """
    dep, arr, idx = pareto(dep, arr)
    cuts = np.r_[a, dep[(dep > a) & (dep < b)], b]
    k = np.searchsorted(dep, cuts[1:], side="left")
    return np.r_[arr, np.inf][k] - cuts[1:], np.diff(cuts), np.r_[idx, -1][k]


def mean_time(dep, arr, a, b, cap=CAP) -> float:
    """E min(J, cap) — средние затраты времени случайного пассажира (интеграл пилы, площадь трапеции)."""
    x, L, _ = saw(dep, arr, a, b)
    lo, hi = np.minimum(x, cap), np.minimum(x + L, cap) # время поезда + время ожидание на остановке, ограниченное константой сверху
    return float(((hi**2 - lo**2) / 2 + cap * (L - (hi - lo))).sum() / (b - a))


def quantile_time(dep, arr, a, b, p=0.9, cap=CAP) -> float:
    """p-квантиль min(J, cap): с вероятностью p затраты не больше этого числа."""
    x, L, _ = saw(dep, arr, a, b)
    xs = np.unique(np.minimum(np.r_[0, x, x + L, cap], cap))
    cdf = np.clip(xs[:, None] - x, 0, L).sum(1) / (b - a) 
    i = np.searchsorted(cdf, p) 
    if i == len(xs): return float(cap)
    return float(xs[i] if i == 0 else xs[i - 1] + (p - cdf[i - 1]) / (cdf[i] - cdf[i - 1]) * (xs[i] - xs[i - 1]))


def headways(times, a, b, plan=None):
    """Возвращает интервалы между соседними отправлениями,
    пересекающие окно [a, b]. При наличии plan нормирует
    интервалы на плановые значения следующих рейсов.
    """
    order = np.argsort(times, kind="stable")
    sorted_times = np.asarray(times, float)[order] # моменты отправления транспорта по расписание.
    window_mask = (sorted_times[:-1] < b) & (sorted_times[1:] >= a)
    intervals = np.diff(sorted_times)[window_mask] # интервалы между соседними отправлениями
    if plan is not None:
        # Сохраняем привязку плана к рейсам, чтобы при расчёте M2 учесть смену частоты по времени суток.
        sorted_plan = np.asarray(plan, float)[order]
        intervals = intervals / sorted_plan[1:][window_mask] # Во сколько раз промежуток до рейса отличается от предусмотренного для него интервала
        intervals = intervals[np.isfinite(intervals)]
    return intervals

def connect(dep1, arr1, dep2, arr2, slack):
    """Возвращает:
        final_arrivals: времена прибытия после пересадки.
        transfer_waits: времена ожидания второго рейса сверх slack.
    """
    next_departures, next_arrivals, _ = pareto(dep2, arr2)
    ready_times = np.asarray(arr1, float) + slack # время после прибития и пересадки
    next_indices = np.searchsorted(next_departures, ready_times, side="left")
    final_arrivals = np.r_[next_arrivals, np.inf][next_indices]
    transfer_waits = np.r_[next_departures, np.inf][next_indices] - ready_times
    return final_arrivals, transfer_waits

def mean_over_passengers(dep, arr, values, a, b) -> float:
    """Среднее values[i] по пассажирам U[a, b]: вес варианта i — длина отрезка окна, на котором выбирают его."""
    x, L, k = saw(dep, arr, a, b)
    ok = (k >= 0) & np.isfinite(x)
    return float((np.asarray(values, float)[k[ok]] * L[ok]).sum() / L[ok].sum()) if ok.any() else np.nan


def mean_wait(times, a, b, cap=CAP) -> float:
    """M1. Среднее ожидание случайного пассажира; для ровных интервалов h равно h/2."""
    return mean_time(times, times, a, b, cap)

def efficiency(times, a, b, plan=None) -> float:
    """M2. КПД расстановки eta = (sum h)^2 / (n sum h^2) = 1 / (1 + CV^2) из (0, 1].
    eta = 1 — интервалы равны; eta = 0.5 — как у случайного (пуассоновского) потока; eta*N — число рейсов
    регулярного маршрута с тем же средним ожиданием."""
    h = headways(times, a, b, plan)
    return float(h.sum() ** 2 / (len(h) * (h**2).sum())) if len(h) >= 2 and h.sum() > 0 else np.nan


def wait_quantile(times, a, b, p=0.9, cap=CAP) -> float:
    """M3. «Гарантированное» ожидание: в доле p случаев ждать придётся не дольше."""
    return quantile_time(times, times, a, b, p, cap)


def sync_index(dep1, arr1, dep2, arr2, slack, a, b, cap=CAP) -> float:
    """T2. Индекс согласованности пересадки sigma = 1 - (фактическое ожидание на пересадке) / (ожидание при
    случайной фазе второго маршрута). 1 — стык без ожидания, 0 — как без координации, < 0 — хуже случайного."""
    fin, wait = connect(dep1, arr1, dep2, arr2, slack) # время прибытия после 2 транспорта и время ожидания
    actual = mean_over_passengers(dep1, fin, wait, a, b) #среднее время ожидания второго транспорта по пассажирам, начинающим поездку в [a,b]
    ride_times = np.asarray(arr1, float) - np.asarray(dep1, float) # массив продолжительностей поездки на первом транспорте.
    ride = mean_over_passengers(dep1, fin, ride_times, a, b) # средняя продолжительность поездки на первом транспорте по пассажирам.
    return 1 - actual / mean_wait(dep2, a + ride + slack, b + ride + slack, cap)
