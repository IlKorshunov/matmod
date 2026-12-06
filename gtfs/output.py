"""Формат и сохранение таблиц и рисунков отчёта."""
import matplotlib
import pandas as pd

from gtfs.config import RES, TABLE_DIR

matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK, MUTED, BLUE, ORANGE = "#0b0b0b", "#52514e", "#2a78d6", "#eb6834"
plt.rcParams.update({"font.family": ["PT Sans", "DejaVu Sans"], "pdf.fonttype": 42, "font.size": 8.5, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": MUTED, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.grid": True, "grid.color": "#e6e5e0", "grid.linewidth": 0.6, "lines.linewidth": 1.6,
                     "legend.frameon": False, "figure.dpi": 150, "savefig.bbox": "tight"})


def save_table(frame: pd.DataFrame, name: str):
    """Сохраняет полные значения в CSV, из которого строятся HTML и PDF."""
    frame.to_csv(TABLE_DIR / f"{name}.csv", index=False)
    print(f"== таблица {name}: {len(frame)} строк")


def save(fig, name):
    fig.savefig(RES / f"{name}.pdf")
    plt.close(fig)
    print(f"== рисунок {name}.pdf")
