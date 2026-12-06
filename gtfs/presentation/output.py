"""Формат и сохранение таблиц и рисунков отчёта."""
import matplotlib
import numpy as np
import pandas as pd

from gtfs.config import RES

matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK, MUTED, BLUE, ORANGE, AQUA = "#0b0b0b", "#52514e", "#2a78d6", "#eb6834", "#1baf7a"
plt.rcParams.update({"font.family": ["PT Sans", "DejaVu Sans"], "pdf.fonttype": 42, "font.size": 8.5, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": MUTED, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.grid": True, "grid.color": "#e6e5e0", "grid.linewidth": 0.6, "lines.linewidth": 1.6,
                     "legend.frameon": False, "figure.dpi": 150, "savefig.bbox": "tight"})
ESC = str.maketrans({"_": r"\_", "%": r"\%", "&": r"\&", "#": r"\#", "→": r"$\to$", "≥": r"$\ge$", "≤": r"$\le$", "σ": r"$\sigma$", "η": r"$\eta$"})


def tex(df: pd.DataFrame, name: str, spec: str | None = None, digits=2):
    """Таблица в results/name.csv и results/name.tex (её подключает отчёт, числа руками не переносятся)."""
    df.to_csv(RES / f"{name}.csv", index=False)
    dig = digits if isinstance(digits, dict) else {}

    def cell(value, col):
        if isinstance(value, (float, np.floating)):
            return "—" if np.isnan(value) else f"{value:.{dig.get(col, digits if isinstance(digits, int) else 2)}f}".replace(".", ",")
        return str(value).translate(ESC)

    rows = [" & ".join(cell(value, column) for value, column in zip(row, df.columns)) + r" \\" for row in df.itertuples(index=False)]
    head = " & ".join(str(column).translate(ESC) for column in df.columns)
    (RES / f"{name}.tex").write_text(f"\\begin{{tabular}}{{{spec or 'l' * df.shape[1]}}}\\toprule\n{head} \\\\ \\midrule\n"
                                     + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n", encoding="utf-8")
    print(f"== таблица {name}: {len(df)} строк")


def save(fig, name):
    fig.savefig(RES / f"{name}.pdf")
    plt.close(fig)
    print(f"== рисунок {name}.pdf")
