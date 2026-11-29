"""Воспроизводит все таблицы и рисунки отчёта в папку results/.

    python run.py            # все задания
    python run.py 1 3        # только задания 1 и 3

Все допущения команды собраны в gtfs/experiments/config.py.
"""

import sys

from gtfs.experiments.audit import task1
from gtfs.experiments.checks import task6
from gtfs.experiments.city import task7
from gtfs.experiments.journeys import task5
from gtfs.experiments.network import task2
from gtfs.experiments.waiting import task3, task4
from gtfs.paths import RES
from gtfs.presentation.city_map import rebuild_map

TASKS = {
    "1": task1,
    "2": task2,
    "3": task3,
    "4": task4,
    "5": task5,
    "6": task6,
    "7": task7,
    "map": rebuild_map,
}


def main():
    selected = sys.argv[1:] or list(TASKS)[:-1]
    invalid = [key for key in selected if key not in TASKS]
    if invalid:
        sys.exit(f"Неизвестное задание: {', '.join(invalid)}. Доступны: {', '.join(TASKS)}")
    RES.mkdir(exist_ok=True)
    for key in selected:
        print(f"\n задание {key}")
        TASKS[key]()


if __name__ == "__main__":
    main()
