"""Пересадка на следующее направление остаётся возможной после пропуска своего."""
import unittest
from types import SimpleNamespace

import pandas as pd
from gtfs.analysis.net import one_transfer


class TransferTest(unittest.TestCase):
    def test_next_allowed_direction(self):
        events = pd.DataFrame([
            (1, "А1", "начало", 0, False), (1, "А1", "пересадка", 300, True),
            (2, "А1", "пересадка", 660, False), (2, "А1", "цель", 1200, True),
            (3, "А2", "пересадка", 720, False), (3, "А2", "цель", 1260, True),
        ], columns=["trip_id", "line", "stop_id", "dep", "last"])
        events["arr"] = events.dep
        walk = pd.DataFrame([("пересадка", "пересадка", 0)], columns=["from_node", "to_node", "walk_seconds"])
        trips = one_transfer(SimpleNamespace(ev=events), {"начало"}, {"цель"}, 300, walk)
        self.assertEqual(list(trips[["line2", "dep2", "arr"]].itertuples(index=False, name=None)), [("А2", 720, 1260)])
