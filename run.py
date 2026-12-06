"""Записывает результаты моделирования в report/tables/ (таблицы) и results/ (графики).

    python run.py            # все задания
    python run.py 1 3        # только задания 1 и 3

Все допущения команды собраны в gtfs/config.py.
"""

import sys

from gtfs.experiments.policies import task1
from gtfs.boundary_values.frequency import task6
from gtfs.experiments.city import task7
from gtfs.experiments.journeys import task5
from gtfs.experiments.network import task2
from gtfs.experiments.waiting import task3, task4
from gtfs.config import RES, TABLE_DIR
from report.refresh_html import refresh_html
from report.build_tables import build_tables

TASKS = {
    "1": task1,
    "2": task2,
    "3": task3,
    "4": task4,
    "5": task5,
    "6": task6,
    "7": task7,
}


def main():
    selected = sys.argv[1:] or list(TASKS)
    tasks = [(number, TASKS[number]) for number in selected]
    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    RES.mkdir(exist_ok=True)
    for number, task in tasks:
        print(f"\n задание {number}")
        task()
    build_tables()
    refresh_html(selected)


if __name__ == "__main__":
    main()
