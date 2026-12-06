"""Пути проекта, даты, окна и выбранные объекты команды 3."""
import datetime as dt
import os
from pathlib import Path

SOURCE_DB = os.getenv("GTFS_SOURCE_DB", "gtfs_task1")
MODEL_DB = os.getenv("GTFS_MODEL_DB", "gtfs_task1_clean")

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FEED = DATA / "ru-spb-feed.zip"
DISTRICTS = DATA / "districts.geojson"
RES = ROOT / "results"
TABLE_DIR = ROOT / "report" / "tables"

WD, WE = dt.date(2026, 11, 16), dt.date(2026, 11, 21)
SECONDS_PER_HOUR = 3600
AM, MD = (7 * SECONDS_PER_HOUR, 10 * SECONDS_PER_HOUR), (12 * SECONDS_PER_HOUR, 15 * SECONDS_PER_HOUR)
WINDOWS = {"утро 07–10": AM, "день 12–15": MD}
DISTRICT_NAMES = ("Приморский", "Петроградский", "Колпинский")
JCAP = 3 * SECONDS_PER_HOUR
ROUTES = ["А127/0", "А211/0", "Тм48/0", "Тб31/0", "Тм3/0", "А115/0", "А396/0"]
HEADWAY_EXAMPLES = ["А211/0", "А115/0", "А396/0"]
STOPS = [
    ("Приморский", 'СТ. МЕТРО "ПИОНЕРСКАЯ"'),
    ("Приморский", 'СТ. МЕТРО "БЕГОВАЯ"'),
    ("Приморский", 'СТ. МЕТРО "КОМЕНДАНТСКИЙ ПРОСПЕКТ"'),
    ("Петроградский", 'СТ. МЕТРО "ПЕТРОГРАДСКАЯ"'),
    ("Петроградский", 'СТ. МЕТРО "СПОРТИВНАЯ"'),
    ("Петроградский", "ШАМШЕВА УЛ."),
    ("Колпинский", "ПРИВОКЗАЛЬНАЯ ПЛ."),
    ("Колпинский", "УЛ. ВЕРЫ СЛУЦКОЙ, УГОЛ ПРОЛЕТАРСКОЙ УЛ."),
    ("Колпинский", "УЛ. ВАВИЛОВА"),
    ("Колпинский", "МЕТАЛЛОСТРОЙ, ПЕТРОЗАВОДСКОЕ ШОССЕ, УГОЛ ЦЕНТРАЛЬНОЙ УЛ."),
]
