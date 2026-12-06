"""Таблицы задания 1 по результатам SQL-проверок исходного и очищенного фида."""
import csv
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile
import pandas as pd
from gtfs.config import FEED, TABLE_DIR
from gtfs.output import save_table

SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


def issue_counts(database):
    """Считает записи для шести запросов bug.sql, включая группы дублей и линии без точек."""
    counts = {}
    with database.execute((SQL_DIR / "bug.sql").read_text()) as cursor:
        while True:
            columns = [field.name for field in cursor.description]
            rows = cursor.fetchall()
            if "affected" in columns: counts[columns[0]] = rows[0][columns.index("affected")] if rows else 0
            elif "trip_ids" in columns: counts["trip_ids"] = sum(len(row[0]) - 1 for row in rows)
            elif "shape_id" in columns: counts["shape_id"] = sum(row[columns.index("trips")] for row in rows)
            else: raise ValueError(f"Неизвестный результат bug.sql: {columns}")
            if not cursor.nextset(): break
    return counts


def audit_tables(source, model):
    """Сопоставляет числа до/после очистки и дополняет их диагностикой исходного расписания."""
    before, after = issue_counts(source), issue_counts(model)
    with ZipFile(FEED) as archive, archive.open("routes.txt") as file:
        routes = csv.DictReader(TextIOWrapper(file, encoding="utf-8-sig", newline=""))
        before["route_id"] = sum(row["transport_type"] == "trolley" and row["route_type"] == "3" for row in routes)
    rules = [
        ("service_id", "Конец календаря раньше начала", "календарей", "Считать конец открытым"),
        ("trip_id", "Рейс без остановок", "рейсов", "Исключить из расчёта"),
        ("trip_ids", "Повтор полного расписания и окон частот", "лишних рейсов", "Оставить один рейс из группы"),
        ("stop_id", "Разнобой регистра и пробелов", "остановок", "Выровнять регистр и пробелы"),
        ("route_id", "У троллейбуса код автобуса", "маршрутов", "Заменить код 3 на 11"),
        ("shape_id", "Указана линия без координат", "рейсов", "Очистить ссылку на линию"),
    ]
    summary = pd.DataFrame([(label, unit, before[key], after[key], action) for key, label, unit, action in rules],
                           columns=["Что проверили", "Единица", "До", "После", "Что сделали"])
    save_table(summary, "t1_problems")
    checks = list(summary[["Что проверили", "До", "Единица"]].itertuples(index=False, name=None))
    with source.execute((SQL_DIR / "feed_profile.sql").read_text()) as cursor:
        while True:
            for label, count in cursor.fetchone()[0].items():
                name, unit = label.rsplit(", ", 1)
                checks.append((name, int(count), unit))
            if not cursor.nextset(): break
    pd.DataFrame(checks, columns=["Что проверили", "В исходном фиде", "Единица"]).to_csv(TABLE_DIR / "t1_problems_full.csv", index=False)
