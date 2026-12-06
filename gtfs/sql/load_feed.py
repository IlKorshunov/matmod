import argparse
import csv
from pathlib import Path
import psycopg
from psycopg import sql

SQL_DIR = Path(__file__).resolve().parent
FEED_DIR = SQL_DIR.parents[1] / "data" / "ru-spb-feed"
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

COLUMNS = {
    "agency": "agency_id agency_name",
    "routes": "route_id agency_id route_short_name route_long_name route_type transport_type",
    "stops": "stop_id stop_name stop_lat stop_lon",
    "shapes": "shape_id shape_pt_lat shape_pt_lon shape_pt_sequence",
    "calendar": "service_id week_mask start_date end_date",
    "calendar_dates": "service_id date exception_type",
    "trips": "route_id service_id trip_id direction_id shape_id",
    "frequencies": "trip_id start_time end_time headway_secs exact_times",
    "stop_times": "trip_id arrival_time departure_time stop_id stop_sequence shape_dist_traveled",
}


def load_table(cursor, table, column_names):
    """Передаёт строки CSV в таблицу по порядку файла, пропуская заголовок."""
    columns = column_names.split()
    target_table = "route_details" if table == "routes" else table
    command = f"COPY lab.{target_table} ({', '.join(columns)}) FROM STDIN"
    with (FEED_DIR / f"{table}.txt").open(encoding="utf-8-sig", newline="") as source:
        with cursor.copy(command) as copy:
            for row in csv.DictReader(source):
                if table == "calendar": row["week_mask"] = "".join(row[day] for day in DAYS)
                copy.write_row([row[name] or None for name in columns])


def load_feed(database, before_cleanup=False):
    """Создаёт схему, загружает данные и сохраняет всё одной транзакцией."""
    with psycopg.connect(dbname=database) as connection, connection.cursor() as cursor:
        cursor.execute("CREATE SCHEMA lab")
        cursor.execute("SET LOCAL search_path TO lab")
        cursor.execute((SQL_DIR / "01_schema.sql").read_text(encoding="utf-8"))
        for table, columns in COLUMNS.items(): load_table(cursor, table, columns)
        if before_cleanup:
            cursor.execute("CREATE VIEW lab.routes AS SELECT * FROM lab.route_details")
        else:
            cursor.execute((SQL_DIR / "fix_bug.sql").read_text(encoding="utf-8"))
            cursor.execute((SQL_DIR / "02_load.sql").read_text(encoding="utf-8"))
        cursor.execute((SQL_DIR / "trip_summary.sql").read_text(encoding="utf-8"))
        cursor.execute(sql.SQL("ALTER DATABASE {} SET search_path TO lab").format(sql.Identifier(database)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Загрузить фид в пустую базу PostgreSQL.")
    parser.add_argument("database", nargs="?")
    parser.add_argument("--before-cleanup", action="store_true", help="сохранить значения до исправлений")
    options = parser.parse_args()
    default_database = "gtfs_task1" if options.before_cleanup else "gtfs_task1_clean"
    load_feed(options.database or default_database, options.before_cleanup)
