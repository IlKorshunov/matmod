"""Проверки смеси приходов на искусственных расписаниях."""

import unittest

import numpy as np

from gtfs.analysis.passenger_models import compare_arrivals, gaussian_mass


class PassengerModelTests(unittest.TestCase):
    def test_uniform_endpoint(self):
        result = compare_arrivals([0, 600, 1200], 0, 1200, share=0)
        self.assertAlmostEqual(result.uniform_mean, 300)
        self.assertAlmostEqual(result.uniform_w90, 540)
        self.assertEqual(result.mixed_mean, result.uniform_mean)
        self.assertEqual(result.mixed_w90, result.uniform_w90)

    def test_mixture_and_wait_for_next_departure(self):
        times = [0, 600, 1200, 1800]
        result = compare_arrivals(times, 0, 1200)
        self.assertAlmostEqual(result.mixed_mean, 0.3 * result.uniform_mean + 0.7 * result.planned_mean)
        self.assertGreater(result.planned_mean, 120)
        self.assertLess(result.mixed_w90, result.uniform_w90)
        self.assertEqual(result.eta, 1)

    def test_no_service_and_gaussian_mass(self):
        result = compare_arrivals([], 0, 1200, share=1)
        self.assertIsNone(result.planned_mean)
        self.assertEqual((result.mixed_mean, result.mixed_w90), (3600, 3600))
        self.assertTrue(np.isnan(result.eta))
        self.assertAlmostEqual(float(gaussian_mass([-60], [60], np.array([0.0]), 54)[0, 0]), 0.73348, places=4)

    def test_invalid_parameters(self):
        with self.assertRaises(ValueError):
            compare_arrivals([600], 0, 1200, sigma=0)
        with self.assertRaises(ValueError):
            compare_arrivals([600], 1200, 1200)
