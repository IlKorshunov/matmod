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


def saw(dep: NDArray[np.float64], arr: NDArray[np.float64], window_start: float, window_end: float) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.intp]]:
    """Разбивает окно [a, b] на интервалы выбора одного варианта поездки.
    Returns:
        tau: минимальное полное время поездки (ожидание + путь) на каждом интервале; inf при отсутствии рейса.
        delta: длительности интервалов прихода пассажиров на один и тот же рейс (попадание в одну и ту же пилу.)
        idx: индексы выбранных вариантов в исходных массивах; -1 при отсутствии рейса.
    """
    dep, arr, idx = pareto(dep, arr)
    cuts = np.r_[window_start, dep[(dep > window_start) & (dep < window_end)], window_end]
    option_indices = np.searchsorted(dep, cuts[1:], side="left")
    return np.r_[arr, np.inf][option_indices] - cuts[1:], np.diff(cuts), np.r_[idx, -1][option_indices]


def mean_time(dep, arr, window_start, window_end, cap=CAP) -> float:
    """E min(J, cap) — средние затраты времени случайного пассажира (интеграл пилы, площадь трапеции)."""
    minimum_times, interval_lengths, _ = saw(dep, arr, window_start, window_end)
    lo, hi = np.minimum(minimum_times, cap), np.minimum(minimum_times + interval_lengths, cap) # время поезда + время ожидание на остановке, ограниченное константой сверху
    return float(((hi**2 - lo**2) / 2 + cap * (interval_lengths - (hi - lo))).sum() / (window_end - window_start))


def quantile_time(dep, arr, window_start, window_end, probability=0.9, cap=CAP) -> float:
    """p-квантиль min(J, cap): с вероятностью p затраты не больше этого числа."""
    minimum_times, interval_lengths, _ = saw(dep, arr, window_start, window_end)
    xs = np.unique(np.minimum(np.r_[0, minimum_times, minimum_times + interval_lengths, cap], cap))
    cdf = np.clip(xs[:, None] - minimum_times, 0, interval_lengths).sum(1) / (window_end - window_start)
    quantile_index = np.searchsorted(cdf, probability)
    if quantile_index == len(xs): return float(cap)
    if quantile_index == 0: return float(xs[0])
    previous = quantile_index - 1
    fraction = (probability - cdf[previous]) / (cdf[quantile_index] - cdf[previous])
    return float(xs[previous] + fraction * (xs[quantile_index] - xs[previous]))


def headways(times, window_start, window_end, plan=None):
    """Возвращает интервалы между соседними отправлениями,
    пересекающие окно [a, b]. При наличии plan нормирует
    интервалы на плановые значения следующих рейсов.
    """
    order = np.argsort(times, kind="stable")
    sorted_times = np.asarray(times, float)[order] # моменты отправления транспорта по расписание.
    window_mask = (sorted_times[:-1] < window_end) & (sorted_times[1:] >= window_start)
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

def mean_over_passengers(dep, arr, values, window_start, window_end) -> float:
    """Среднее values[i] по пассажирам U[a, b]: вес варианта i — длина отрезка окна, на котором выбирают его."""
    minimum_times, interval_lengths, option_indices = saw(dep, arr, window_start, window_end)
    ok = (option_indices >= 0) & np.isfinite(minimum_times)
    return float((np.asarray(values, float)[option_indices[ok]] * interval_lengths[ok]).sum() / interval_lengths[ok].sum()) if ok.any() else np.nan


def mean_wait(times, window_start, window_end, cap=CAP) -> float:
    """M1. Среднее ожидание случайного пассажира; для ровных интервалов h равно h/2."""
    return mean_time(times, times, window_start, window_end, cap)

def efficiency(times, window_start, window_end, plan=None) -> float:
    """M2. КПД расстановки eta = (sum h)^2 / (n sum h^2) = 1 / (1 + CV^2) из (0, 1].
    eta = 1 — интервалы равны; eta = 0.5 — как у случайного (пуассоновского) потока; eta*N — число рейсов
    регулярного маршрута с тем же средним ожиданием."""
    intervals = headways(times, window_start, window_end, plan)
    return float(intervals.sum() ** 2 / (len(intervals) * (intervals**2).sum())) if len(intervals) >= 2 and intervals.sum() > 0 else np.nan


def wait_quantile(times, window_start, window_end, probability=0.9, cap=CAP) -> float:
    """M3. «Гарантированное» ожидание: в доле p случаев ждать придётся не дольше."""
    return quantile_time(times, times, window_start, window_end, probability, cap)


def sync_index(dep1, arr1, dep2, arr2, slack, window_start, window_end, cap=CAP) -> float:
    """T2. Индекс согласованности пересадки sigma = 1 - (фактическое ожидание на пересадке) / (ожидание при
    случайной фазе второго маршрута). 1 — стык без ожидания, 0 — как без координации, < 0 — хуже случайного."""
    fin, wait = connect(dep1, arr1, dep2, arr2, slack) # время прибытия после 2 транспорта и время ожидания
    actual = mean_over_passengers(dep1, fin, wait, window_start, window_end) #среднее время ожидания второго транспорта по пассажирам, начинающим поездку в [a,b]
    ride_times = np.asarray(arr1, float) - np.asarray(dep1, float) # массив продолжительностей поездки на первом транспорте.
    ride = mean_over_passengers(dep1, fin, ride_times, window_start, window_end) # средняя продолжительность поездки на первом транспорте по пассажирам.
    return 1 - actual / mean_wait(dep2, window_start + ride + slack, window_end + ride + slack, cap)
