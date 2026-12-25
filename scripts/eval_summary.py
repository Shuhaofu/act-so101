"""Summarize eval/results.csv per method: success rate with Wilson 95% CI, per-region counts, median time of successes."""
import csv, math, statistics, sys
from collections import defaultdict
rows = [r for r in csv.DictReader(open(sys.argv[1] if len(sys.argv) > 1 else "eval/results.csv")) if r["success"] in ("0", "1")]
def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h
by = defaultdict(list)
for r in rows: by[r["method"]].append(r)
for m, rs in by.items():
    k = sum(r["success"] == "1" for r in rs); n = len(rs); lo, hi = wilson(k, n)
    reg = defaultdict(lambda: [0, 0])
    for r in rs: reg[r["region"]][0] += r["success"] == "1"; reg[r["region"]][1] += 1
    t = [float(r["time_s"]) for r in rs if r["success"] == "1"]
    print(f"{m:12s} {k}/{n} = {k/n:.1%}  (Wilson 95% CI {lo:.1%}–{hi:.1%})  median success time {statistics.median(t) if t else float('nan'):.1f} s")
    print("   per region: " + "  ".join(f"R{g}: {a}/{b}" for g, (a, b) in sorted(reg.items())))
