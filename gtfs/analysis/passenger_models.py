"""Сравнение равномерного прихода и смеси с приходом под конкретные рейсы."""
from typing import NamedTuple
import numpy as np
from scipy.special import ndtr
from . import metrics

DEFAULT_SHARE = 0.7
DEFAULT_LEAD = 120.0
DEFAULT_SIGMA = 54.0

class ArrivalComparison(NamedTuple):
    uniform_mean: float
    uniform_w90: float
    planned_mean: float | None
    mixed_mean: float
    mixed_w90: float
    eta: float

def gaussian_mass(left, right, centres, sigma):
    """Масса каждой нормали на каждом интервале. Возвращает матрицу интервалы на центры."""
    lo = (np.asarray(left)[:, None] - centres) / sigma # нормализация к N(0,1 )
    hi = (np.asarray(right)[:, None] - centres) / sigma
    return np.where(lo >= 0, ndtr(-lo) - ndtr(-hi), ndtr(hi) - ndtr(lo)) # ndtr -  функция распределения стандартного нормального закона; вероятность попадания в интервал


def compare_arrivals(times, window_start, window_end, share=DEFAULT_SHARE, lead=DEFAULT_LEAD, sigma=DEFAULT_SIGMA, cap=metrics.CAP) -> ArrivalComparison:
    times = np.sort(times)
    if not np.isfinite([window_start, window_end, share, lead, sigma, cap]).all() or not np.isfinite(times).all():
        raise ValueError("Времена и параметры модели должны быть конечными")
    if window_start >= window_end or not 0 <= share <= 1 or lead < 0 or sigma <= 0 or cap <= 0:
        raise ValueError("Нужны window_start < window_end, 0 ≤ доля ≤ 1, опережение ≥ 0, разброс и потолок > 0")

    uniform_mean = metrics.mean_wait(times, window_start, window_end, cap)
    uniform_w90 = metrics.wait_quantile(times, window_start, window_end, cap=cap)
    eta = metrics.efficiency(times, window_start, window_end)

    centres = times - lead
    centres = centres[(centres >= window_start - 9 * sigma) & (centres <= window_end + 9 * sigma)]
    total = gaussian_mass([window_start], [window_end], centres, sigma).sum()
    if total < 1e-12:
        return ArrivalComparison(uniform_mean, uniform_w90, None, uniform_mean, uniform_w90, eta)

    cuts = np.unique(np.r_[window_start, times[(times > window_start) & (times < window_end)], window_end])
    left, right = cuts[:-1], cuts[1:]
    departures = np.r_[times, np.inf][np.searchsorted(times, right)]
    ramp = np.clip(departures - cap, left, right)
    planned_integral = cap * gaussian_mass(left, ramp, centres, sigma).sum()

    available = ramp < right
    lo, hi = ramp[available], right[available]
    lower_z = (lo[:, None] - centres) / sigma
    upper_z = (hi[:, None] - centres) / sigma
    lower_pdf = np.exp(-0.5 * lower_z**2) / np.sqrt(2 * np.pi)
    upper_pdf = np.exp(-0.5 * upper_z**2) / np.sqrt(2 * np.pi)
    planned_integral += np.sum(
        (departures[available, None] - centres) * gaussian_mass(lo, hi, centres, sigma)
        - sigma * (lower_pdf - upper_pdf)
    )
    planned_mean = float(planned_integral / total)
    mixed_mean = (1 - share) * uniform_mean + share * planned_mean
    if share == 0:
        return ArrivalComparison(uniform_mean, uniform_w90, planned_mean, uniform_mean, uniform_w90, eta)

    low, high = 0.0, cap
    for _ in range(32):
        candidate = (low + high) / 2
        within = np.clip(departures - candidate, left, right)
        mass_uniform = (right - within).sum() / (window_end - window_start)
        mass_planned = gaussian_mass(within, right, centres, sigma).sum() / total
        if (1 - share) * mass_uniform + share * mass_planned >= 0.9:
            high = candidate
        else:
            low = candidate
    return ArrivalComparison(uniform_mean, uniform_w90, planned_mean, mixed_mean, high, eta)
