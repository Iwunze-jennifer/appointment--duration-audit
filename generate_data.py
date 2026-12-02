"""
Generate synthetic video consultation join and leave events.

The point of this dataset is that a plausible-looking "appointment length"
column can be derived from it that is not appointment length at all. The
generator produces the raw events only. The wrong field and the right field are
both built in analysis.sql, so the derivation is visible rather than assumed.

Nothing here is real. No real organisation, clinician or patient is represented.
"""

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

RANDOM_SEED = 20261202
N = 12_000
START = datetime(2026, 1, 5, 9, 0)
OUT = Path(__file__).parent / "data"

SERVICES = {
    "Initial Assessment": 75,
    "Follow-up":          25,
    "Titration Review":   30,
    "Therapy Session":    55,
    "Feedback":           40,
}

# How each meeting goes. The proportions matter: the two absence cases are what
# make the derived field wrong, and together they are less than one row in six,
# which is small enough that the field's overall average still looks sensible.
PATTERNS = [
    ("both_attend",        0.70),
    ("patient_no_show",    0.09),   # clinician sits in an empty room
    ("clinician_no_show",  0.03),   # patient sits in an empty room
    ("short_overlap",      0.08),   # both join, but barely together
    ("clinician_early",    0.07),   # clinician opens the room well in advance
    ("clinician_lingers",  0.03),   # clinician stays to write notes
]


def main() -> None:
    rng = random.Random(RANDOM_SEED)
    OUT.mkdir(exist_ok=True)

    names = [p for p, _ in PATTERNS]
    weights = [w for _, w in PATTERNS]
    rows = []

    for i in range(1, N + 1):
        service = rng.choice(list(SERVICES))
        planned = SERVICES[service]
        pattern = rng.choices(names, weights=weights, k=1)[0]

        base = START + timedelta(
            days=rng.randint(0, 180),
            hours=rng.randint(0, 7),
            minutes=rng.choice([0, 15, 30, 45]),
        )

        cj = cl = pj = pl = None

        if pattern == "both_attend":
            cj = base + timedelta(minutes=rng.randint(-3, 2))
            pj = base + timedelta(minutes=rng.randint(-2, 6))
            together = max(5, int(rng.gauss(planned * 0.92, planned * 0.15)))
            pl = max(cj, pj) + timedelta(minutes=together)
            cl = pl + timedelta(minutes=rng.randint(0, 3))

        elif pattern == "patient_no_show":
            # The clinician joins and waits. No patient events at all.
            cj = base + timedelta(minutes=rng.randint(-3, 2))
            cl = cj + timedelta(minutes=rng.randint(5, 18))

        elif pattern == "clinician_no_show":
            pj = base + timedelta(minutes=rng.randint(-2, 6))
            pl = pj + timedelta(minutes=rng.randint(4, 15))

        elif pattern == "short_overlap":
            cj = base + timedelta(minutes=rng.randint(-3, 2))
            # patient joins very late, near the end of the clinician's session
            cl = cj + timedelta(minutes=planned)
            pj = cl - timedelta(minutes=rng.randint(2, 9))
            pl = pj + timedelta(minutes=rng.randint(1, 6))
            cl = max(cl, pl)

        elif pattern == "clinician_early":
            cj = base - timedelta(minutes=rng.randint(12, 40))
            pj = base + timedelta(minutes=rng.randint(-2, 6))
            together = max(5, int(rng.gauss(planned * 0.9, planned * 0.15)))
            pl = pj + timedelta(minutes=together)
            cl = pl + timedelta(minutes=rng.randint(0, 3))

        else:  # clinician_lingers
            cj = base + timedelta(minutes=rng.randint(-3, 2))
            pj = base + timedelta(minutes=rng.randint(-2, 6))
            together = max(5, int(rng.gauss(planned * 0.9, planned * 0.15)))
            pl = max(cj, pj) + timedelta(minutes=together)
            cl = pl + timedelta(minutes=rng.randint(10, 35))

        rows.append({
            "appointment_id": f"APPT-{i:06d}",
            "service": service,
            "planned_minutes": planned,
            "pattern": pattern,
            "clinician_join":  _fmt(cj),
            "clinician_leave": _fmt(cl),
            "patient_join":    _fmt(pj),
            "patient_leave":   _fmt(pl),
        })

    path = OUT / "meeting_events.csv"
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"{len(rows):,} meetings written to {path}")
    for name, _ in PATTERNS:
        n = sum(1 for r in rows if r["pattern"] == name)
        print(f"  {name:<18} {n:>6,}  {100 * n / len(rows):>5.1f}%")


def _fmt(dt):
    return "" if dt is None else dt.isoformat(sep=" ", timespec="seconds")


if __name__ == "__main__":
    main()
