"""Искусственные расписания и границы расчёта. PostgreSQL для этих тестов не нужен."""
import unittest

import numpy as np

from gtfs.analysis import metrics
from gtfs.boundary_values.examples import regular_departures, route_values, synthetic_results
from gtfs.boundary_values.properties import faster_feeder, more_frequent_connection, phase_checks, property_counts, stop_evening_service
from gtfs.config import JCAP


class BoundaryValuesTest(unittest.TestCase):
    def test_synthetic_predictions(self):
        for name, indicators, expected, actual in synthetic_results():
            with self.subTest(schedule=name, indicators=indicators):
                np.testing.assert_allclose(actual, expected, rtol=0, atol=0.0005, equal_nan=True)

    def test_metric_properties(self):
        trials = 2000
        np.testing.assert_array_equal(property_counts(trials), [trials, trials, trials])

    def test_connection_phases(self):
        scores, gains = phase_checks()
        shifts = np.arange(6)
        np.testing.assert_allclose(scores, 50 / (shifts ** 2 + (10 - shifts) ** 2))
        np.testing.assert_allclose(gains, [0] * 11 + [15] * 4)

    def test_evening_service(self):
        np.testing.assert_allclose(stop_evening_service(), [(25 / 34, 3.4), (1, 5)])

    def test_faster_feeder(self):
        np.testing.assert_allclose(faster_feeder(), [(40.5, 0, 1), (40.5, 4, 1 - 4 / 7.5)])

    def test_more_frequent_connection(self):
        np.testing.assert_allclose(more_frequent_connection(), [(47, 4, 0.6), (46, 3, 0.4)])

    def test_window_endpoints(self):
        # Генератор исключает end. Пассажир, пришедший до конца окна, может сесть на рейс ровно на границе.
        np.testing.assert_array_equal(regular_departures(30, 0, 60), [0, 30])
        np.testing.assert_allclose(route_values([0, 60]), [30, np.nan, 54])
        np.testing.assert_allclose(route_values([0]), [60, np.nan, 60])

    def test_unsorted_departures(self):
        np.testing.assert_allclose(route_values([60, 10, 0, 30]), route_values([0, 10, 30, 60]))
        # При сортировке времена сохраняют привязку к плану соответствующего рейса.
        np.testing.assert_allclose(metrics.headways([30, 0, 10], 0, 30, [20, 1, 10]), [1, 1])

    def test_all_departures_outside_window(self):
        np.testing.assert_allclose(route_values([0, 5], 10, 70), [60, np.nan, 60])
        # До рейса на 70-й минуте ждут от 10 до 70 минут, с потолком ожидания 60 минут.
        np.testing.assert_allclose(route_values([70]), [2350 / 60, np.nan, 60])

    def test_no_reachable_transfer(self):
        # Пересадка возможна с секунды 600. Единственный рейс второго плеча уходит на секунду раньше.
        legs = [0, 600], [300, 900], [599], [1199], 300
        arrivals, waits = metrics.connect(*legs)
        self.assertTrue(np.isposinf(arrivals).all() and np.isposinf(waits).all())
        self.assertEqual(metrics.mean_time(legs[0], arrivals, 0, 3600, cap=JCAP), JCAP)
        self.assertTrue(np.isnan(metrics.sync_index(*legs, 0, 3600)))

    def test_zero_headway(self):
        np.testing.assert_allclose(route_values([30, 30]), [37.5, np.nan, 60])

    def test_departure_before_time_origin(self):
        np.testing.assert_allclose(route_values([-1, 10], 0, 10), [5, np.nan, 9])
