"""Запуск искусственных примеров без подключения к PostgreSQL."""
from gtfs.boundary_values.examples import synthetic_table
from gtfs.boundary_values.properties import property_table
from report.build_tables import build_tables
from gtfs.output import save_table
from gtfs.config import TABLE_DIR

if __name__ == "__main__":
    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    save_table(synthetic_table(), "t3_synthetic")
    save_table(property_table(), "t6_properties")
    build_tables()
