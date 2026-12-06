"""Собрать просмотр таблиц и печатные фрагменты из CSV: python3 report/build_tables.py."""
import csv
import json
import re
from pathlib import Path

REPORT = Path(__file__).resolve().parent
# Вторая колонка задаёт ширину столбцов при печати. Подробные выборки доступны в HTML и CSV.
TABLES = {
    "t1_policies": ("Пять способов прочитать один фид", "p{5.4cm}rrrrrr"),
    "t1_problems": ("Шесть исправлений · до и после", "p{5.5cm}lrrp{4.9cm}"),
    "t1_problems_full": ("Первичный аудит · все проверки", ""),
    "t1_sizes": ("Сколько строк в каждой таблице фида", "lr"),
    "t1_version": ("Версия исходного архива", "lp{11.5cm}"),
    "t2_centre": ("Доступность Гостиного двора из трёх районов", "lrrr"),
    "t2_hub_lines": ("Направления с высоким посредничеством", "llrr"),
    "t2_hub_stops": ("Узловые остановки", ""),
    "t2_removal": ("Что меняется при удалении маршрута · примеры", "llrr"),
    "t2_removal_full": ("Что меняется при удалении каждого маршрута", ""),
    "t2_sizes": ("Размеры графов остановок и направлений", "lrr"),
    "t2_transfers": ("Среднее число пересадок между районами", "lrrrr"),
    "t2_walk": ("Как радиус ходьбы меняет связность", "rrrrrr"),
    "t3_arrival_models": ("Ожидание при случайном приходе и приходе под рейс", "lrrrrrr"),
    "t3_plan": ("Равномерность по часам отправления и по плану", "lp{5.6cm}rrr"),
    "t3_routes": ("Семь направлений · утро, день, будни и суббота", "llrrrrrrrr"),
    "t3_synthetic": ("Искусственные расписания · прогноз и расчёт", "p{7cm}lll"),
    "t4_stops": ("Ожидание на десяти остановках", "p{5.2cm}llrrrrrr"),
    "t4_weights": ("Как меняется оценка при двойном весе поездок к метро", ""),
    "t5_links": ("Основные сочетания маршрутов для пересадки", "p{5.6cm}rp{5.2cm}rrrr"),
    "t5_pairs": ("Прямая поездка и поездка с пересадкой", "p{5.6cm}rrrrrrr"),
    "t5_slack": ("Как запас на стыке меняет выводы · сравнение", "p{5.6cm}rrrrrrrrr"),
    "t5_slack_long": ("Результаты для каждой пары и каждого запаса", ""),
    "t6_baseline": ("Связь показателей с числом отправлений в час", "lrr"),
    "t6_lines_all": ("Все направления трёх районов · утро", ""),
    "t6_points_all": ("Все остановочные точки трёх районов · утро", ""),
    "t6_properties": ("Свойства показателей и контрпримеры", "p{4.4cm}p{5.7cm}p{5.6cm}"),
    "t6_rank": ("Где частота и среднее ожидание дают разный порядок", "p{6.2cm}lrrrrrr"),
    "t7_city": ("Показатели по видам транспорта во всём городе", "lrrrrrrr"),
    "t7_city_lines": ("Утренние показатели каждого направления города", ""),
    "t7_city_points": ("Утренние показатели каждой точки города", ""),
    "t7_points": ("Утренние показатели по районам", "lrrrrr"),
}

TEX_ESCAPE = str.maketrans({"_": r"\_", "%": r"\%", "&": r"\&", "#": r"\#", "$": r"\$", "{": r"\{", "}": r"\}",
                            "→": r"$\to$", "≤": r"$\le$", "≥": r"$\ge$", "η": r"$\eta$", "σ": r"$\sigma$"})


def display(value, column):
    """Формат для чтения. CSV сохраняет исходную точность."""
    if value == "": return "—"
    if re.fullmatch(r"-?\d+\.\d+(?:[Ee][+-]?\d+)?", value):
        digits = 3 if any(marker in column for marker in ("η", "σ", "S2", "корреляция", "посредничество")) else 2
        if "посредничество" in column or "рост числа пересадок" in column: digits = 5
        return f"{float(value):.{digits}f}".rstrip("0").rstrip(".").replace(".", ",")
    return value


def build_tables():
    folder = REPORT / "tables"
    generated = REPORT / "generated"
    generated.mkdir(exist_ok=True)
    catalog = {}
    for name, (title, layout) in TABLES.items():
        path = folder / f"{name}.csv"
        if not path.exists(): continue  # Разрешён выборочный запуск одного задания.
        with path.open(encoding="utf-8", newline="") as file:
            header, *records = csv.reader(file)
        rows = [[display(value, column) for value, column in zip(record, header, strict=True)] for record in records]
        catalog[name] = {"title": title, "header": header, "rows": rows}
        if layout:
            lines = [" & ".join(value.translate(TEX_ESCAPE) for value in row) + r" \\" for row in [header, *rows]]
            table = [r"\begin{tabular}{" + layout + r"}\toprule", lines[0] + r" \midrule", *lines[1:], r"\bottomrule\end{tabular}"]
            (generated / f"{name}.tex").write_text("\n".join(table) + "\n", encoding="utf-8")
    page = (REPORT / "tables_template.html").read_text(encoding="utf-8")
    payload = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    (folder / "index.html").write_text(page.replace("TABLES_JSON", payload), encoding="utf-8")


if __name__ == "__main__": build_tables()
