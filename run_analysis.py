"""
Load the generated events into SQLite, run analysis.sql, print every result and
write the charts used in the README.
"""

import csv
import sqlite3
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
DATA = HERE / "data"
CHARTS = HERE / "charts"

INK = "#1f2a37"
MUTED = "#8a94a6"
ACCENT = "#2e6f9e"
WARN = "#b4553f"

COLUMNS = [
    ("appointment_id", "TEXT"), ("service", "TEXT"),
    ("planned_minutes", "INTEGER"), ("pattern", "TEXT"),
    ("clinician_join", "TEXT"), ("clinician_leave", "TEXT"),
    ("patient_join", "TEXT"), ("patient_leave", "TEXT"),
]


def load() -> sqlite3.Connection:
    path = DATA / "meeting_events.csv"
    if not path.exists():
        sys.exit(f"missing {path}. Run generate_data.py first.")
    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE meeting_events "
        f"({', '.join(f'{c} {t}' for c, t in COLUMNS)})"
    )
    with path.open() as f:
        rows = list(csv.DictReader(f))

    def cast(v, t):
        if v == "":
            # Timestamps must be NULL, not empty string: strftime('') returns
            # NULL anyway, but an empty string would compare as the smallest
            # value in MIN/MAX and silently change the answer.
            return None
        return int(v) if t == "INTEGER" else v

    con.executemany(
        f"INSERT INTO meeting_events VALUES ({', '.join('?' * len(COLUMNS))})",
        [tuple(cast(r[c], t) for c, t in COLUMNS) for r in rows],
    )
    con.commit()
    return con


def show(con, view, title):
    cur = con.execute(f"SELECT * FROM {view}")
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    widths = [max(len(c), *(len(str(r[i])) for r in rows)) for i, c in enumerate(cols)]
    print(f"\n{title}")
    print("-" * (sum(widths) + 3 * len(cols)))
    print("   ".join(c.ljust(widths[i]) for i, c in enumerate(cols)))
    for r in rows:
        print("   ".join(str(v).ljust(widths[i]) for i, v in enumerate(r)))
    return rows


def style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=9)
    ax.set_axisbelow(True)


def chart_distributions(con):
    pub = [r[0] for r in con.execute(
        "SELECT published_minutes FROM duration WHERE published_minutes IS NOT NULL")]
    tog = [r[0] for r in con.execute(
        "SELECT together_minutes FROM duration WHERE together_minutes IS NOT NULL")]
    bins = range(0, 150, 5)
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.hist(pub, bins=bins, color=WARN, alpha=0.75, label="Published duration field")
    ax.hist(tog, bins=bins, color=ACCENT, alpha=0.75, label="Time both were present")
    ax.yaxis.grid(True, color="#e8ebf0", linewidth=0.8)
    ax.set_xlabel("Minutes", color=INK, fontsize=9)
    ax.set_ylabel("Meetings", color=INK, fontsize=9)
    ax.set_title("Two fields that both look like appointment length",
                 color=INK, fontsize=11, loc="left", pad=12)
    ax.legend(frameon=False, fontsize=9)
    style(ax)
    fig.tight_layout()
    fig.savefig(CHARTS / "distributions.png", dpi=160)
    plt.close(fig)


def chart_composition(rows):
    """One stacked bar, labelled directly. No legend, no axis."""
    order = {
        "Both joined and overlapped": ACCENT,
        "Only one party ever joined": WARN,
        "Both joined, under 5 min together": "#d99a6c",
    }
    LOOKUP = {"Both joined, under 5 min together": "Both joined, together under 5 minutes"}
    seq = [(lab, next(r[2] for r in rows if r[0] == LOOKUP.get(lab, lab)), col)
           for lab, col in order.items()]

    fig, ax = plt.subplots(figsize=(8.4, 2.9))
    left = 0.0
    for lab, pct, col in seq:
        ax.barh([0], [pct], left=left, color=col, height=0.42,
                label=f"{lab}  ({pct}%)")
        ax.text(left + pct / 2, 0, f"{pct}%", ha="center", va="center",
                color="white", fontsize=11, fontweight="bold")
        left += pct

    ax.set_xlim(0, 100)
    ax.set_ylim(-0.4, 0.4)
    ax.axis("off")
    ax.legend(frameon=False, fontsize=9, loc="upper center",
              bbox_to_anchor=(0.5, -0.08), ncol=3, handlelength=1.1,
              columnspacing=1.6, labelcolor=INK)
    ax.set_title("What is actually inside the rows the average is taken over",
                 color=INK, fontsize=11, loc="left", pad=10)
    fig.tight_layout()
    fig.savefig(CHARTS / "composition.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


def main():
    CHARTS.mkdir(exist_ok=True)
    con = load()
    con.executescript((HERE / "analysis.sql").read_text())

    show(con, "q1_looks_fine", "1. The published field, service by service. Nothing looks wrong.")
    comp = show(con, "q2_what_is_in_there", "2. What the rows actually contain")
    show(con, "q3_overstatement", "3. Published against time together, both parties present only")
    show(con, "q4_headline", "4. The headline")
    show(con, "q5_by_pattern", "5. Where the phantom time comes from")

    chart_distributions(con)
    chart_composition(comp)
    print(f"\ncharts written to {CHARTS}")


if __name__ == "__main__":
    main()
