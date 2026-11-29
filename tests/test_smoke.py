"""Проверка запуска стартового загрузчика на учебном GTFS."""

import unittest
from pathlib import Path

from gtfs.feed.gtfs_tools import Feed, gaps, parse_time

FEED = Path(__file__).resolve().parents[1] / "data" / "sample_feed.zip"


class StarterFeedTests(unittest.TestCase):
    def test_starter_feed(self):
        assert parse_time("25:07:30") == 90450
        feed = Feed(FEED, expand_frequencies=False)
        weekday = feed.parse_date("2026-11-16")      # понедельник
        holiday = feed.parse_date("2026-11-04")      # среда, но по исключению выходной
        deps = feed.departures("S2", weekday)
        assert deps and all(a.time <= b.time for a, b in zip(deps, deps[1:]))
        assert any(d.time >= 24 * 3600 for d in deps), "нет рейсов после полуночи"
        assert {d.route_name for d in deps} == {"1", "2"}
        expanded = Feed(FEED)
        assert len(expanded.departures("S4", weekday)) > len(feed.departures("S4", weekday)), "frequencies.txt не развернулся"
        assert feed.frequency_headway("R3_tpl", 8 * 3600) == 480
        assert len(feed.departures("S2", holiday)) < len(deps), "исключение календаря не применилось"
        assert min(gaps([d.time for d in deps])) >= 0
        assert all(d.route_name != "1" for d in feed.departures("S4", weekday)), "конечная попала в отправления"
