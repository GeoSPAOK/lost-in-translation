"""One chart style shared by every notebook figure."""

import matplotlib.pyplot as plt

from text2sql.config import FIGURE_DIR

ACCENT = "#257de0"
CONTEXT = "#8c8c8c"
# One fixed colour per language in every chart that compares the two
LANGUAGE_COLORS = {"en": ACCENT, "ur": "#f47230"}
INK = "#191919"
MUTED = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"


def use_style():
    """Apply the shared look: white surface, hairline grid, quiet axes."""
    plt.rcParams.update(
        {
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
            "figure.dpi": 90,
            "savefig.dpi": 200,
            "savefig.bbox": "tight",
            "font.family": "sans-serif",
            "font.sans-serif": ["Segoe UI", "DejaVu Sans"],
            "font.size": 10,
            "text.color": INK,
            "axes.labelcolor": MUTED,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "axes.edgecolor": AXIS,
            "axes.linewidth": 0.8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "axes.axisbelow": True,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "axes.titlesize": 12,
            "axes.titleweight": "semibold",
            "axes.titlelocation": "left",
            "legend.frameon": False,
            "xtick.major.size": 0,
            "ytick.major.size": 0,
        }
    )


def save_figure(fig, name):
    """Save a figure as PNG under reports/figures and return its path."""
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    path = FIGURE_DIR / f"{name}.png"
    fig.savefig(path)
    return path
