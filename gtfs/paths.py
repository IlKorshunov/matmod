"""Пути к данным, шаблонам и результатам проекта."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FEED = DATA / "ru-spb-feed.zip"
DISTRICTS = DATA / "districts.geojson"
OUT = ROOT / "out"
RES = ROOT / "results"
SOURCE = ROOT / "dashboard"
