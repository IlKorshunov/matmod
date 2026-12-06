"""Проверка регулярности остановки, времени поездки и согласованности пересадки."""
import re

import numpy as np
import pandas as pd
from gtfs.boundary_values.examples import regular_departures, route_values, stop_summary, stop_values, transfer_values
from gtfs.boundary_values.parameters import PROPERTY_TRIALS, SECONDS_PER_MINUTE, WINDOW_MINUTES


def property_counts(trials=PROPERTY_TRIALS):
    """Число успешных проверок переноса окна, монотонности M1 и M3 на тех же расписаниях."""
    random = np.random.default_rng(42)
    passed = np.zeros(3, dtype=int)
    for _ in range(trials):
        departures = np.r_[0, random.choice(np.arange(1, WINDOW_MINUTES), size=6, replace=False), WINDOW_MINUTES]
        original = route_values(departures)
        night = route_values(departures + 1430, 1430, 1430 + WINDOW_MINUTES) 
        with_extra = route_values(np.append(departures, random.uniform(0, WINDOW_MINUTES)))
        passed += (np.allclose(original, night), with_extra[0] <= original[0] + 1e-9, with_extra[2] <= original[2] + 1e-9)
    return passed


def stop_evening_service():
    """Два маршрута к одной цели. Вечером остаётся первый из двух."""
    first = regular_departures(10)
    daytime = stop_summary([(1, first), (1, first + 2)])
    evening = stop_summary([(1, first)])
    return [(summary["S2"], summary["S1"] / SECONDS_PER_MINUTE) for summary in (daytime, evening)]


def faster_feeder():
    """Первое плечо ускорили на 4 минуты, пересадочный автобус сохранил расписание."""
    return [transfer_values(3, first_headway=15, first_ride=ride, second_headway=15,
                            second_offset=15, second_ride=18) for ride in (12, 8)]


def more_frequent_connection():
    """На втором плече новый такт 10 вместо 20 минут, первый стык на минуту раньше."""
    return [transfer_values(3, first_headway=20, first_ride=12, second_headway=headway,
                            second_offset=offset, second_ride=18) for headway, offset in ((20, 19), (10, 18))]


def phase_checks():
    """Перебирает сдвиги отправлений при неизменных интервалах обоих маршрутов."""
    scores = [stop_values(shift)[1] for shift in range(6)]
    gains = []
    for offset in range(15):
        options = dict(first_headway=15, second_headway=15, second_offset=offset, second_ride=18)
        before = transfer_values(3, first_ride=12, **options)[0]
        after = transfer_values(3, first_ride=8, **options)[0]
        gains.append(before - after)
    return np.asarray(scores), np.asarray(gains)


def property_table():
    """Интуитивный прогноз, изменение расписания и рассчитанные значения для задания 6."""
    (day_score, day_wait), (evening_score, evening_wait) = stop_evening_service()
    (old_time, old_wait, _), (new_time, new_wait, _) = faster_feeder()
    (_, before_wait, before_score), (_, after_wait, after_score) = more_frequent_connection()
    scores, gains = phase_checks()
    rows = [
        ("S2: разнести отправления двух линий", "Такт 10 мин, сдвиг второй линии от 0 до 5 мин",
         f"Рост на {sum(np.diff(scores) > 0)} из 5 шагов. Максимум {max(scores):g}"),
        ("T1: раньше прибыть на пересадку", "Для всех 15 фаз второго автобуса ускорили первое плечо на 4 мин",
         f"Без изменения: {np.isclose(gains, 0).sum()} фаз. Выигрыш 15 мин: {np.isclose(gains, 15).sum()} фазы"),
        ("S2: после снятия линии равномерность упадёт?", "Одна цель. Интервалы 2 и 8 мин заменены тактом 10 мин",
         f"S2 {day_score:.3f} → {evening_score:.3f}. Ожидание {day_wait:g} → {evening_wait:g} мин"),
        ("T1: ускорение первого плеча на 4 мин сократит поездку?", "Ехали 12 мин, теперь 8. Второй автобус по-прежнему уходит на 15-й минуте цикла",
         f"T1 {old_time:g} → {new_time:g} мин. После перехода ждут {old_wait:g} → {new_wait:g} мин"),
        ("T2: при меньшем ожидании индекс вырастет?", "Второй маршрут меняет такт с 20 на 10 мин и сдвигает стык на минуту раньше",
         f"После перехода ждут {before_wait:g} → {after_wait:g} мин. T2 {before_score:.1f} → {after_score:.1f}"),
    ]
    return pd.DataFrame([(label, change, re.sub(r"(?<=\d)\.(?=\d)", ",", result)) for label, change, result in rows],
                        columns=["Свойство", "Как проверено", "Результат"])
