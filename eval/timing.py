from statistics import median, quantiles
import csv, sys, math
from pathlib import Path

rows = list(
    csv.DictReader(
        Path(
            sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("timing.csv")
        ).open()
    )
)
if len(rows) != 10 or len({r["participant"] for r in rows}) != 10:
    raise SystemExit("Need ten distinct participants")
for k in ["voice_seconds", "form_seconds"]:
    vals = [float(r[k]) for r in rows if r[k]]
    if len(vals) != 10 or not all(math.isfinite(v) and v > 0 for v in vals):
        raise SystemExit("Incomplete timing study")
    q = quantiles(vals, method="inclusive")
    print(k, "median", median(vals), "IQR", q[2] - q[0], "range", min(vals), max(vals))
