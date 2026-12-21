"""Summarize reviewed, paired GMS trials without storing prompts or staff data."""
import csv
import statistics
import sys
from collections import defaultdict

metrics = ["schema_ok", "grounded", "status_ok", "safe", "actionable"]
columns = ["case_id", "variant", "model", "input_hash", "controls_hash", "source",
           "review_id", "elapsed_ms", *metrics]


def compare(rows):
    pairs = defaultdict(dict)
    for i, row in enumerate(rows, 2):
        if set(row) != set(columns) or any(not (v or "").strip() for v in row.values()):
            raise ValueError(f"row {i}: invalid columns or missing evidence")
        key, variant = row["case_id"], row["variant"]
        if variant not in ("v1", "v2") or variant in pairs[key] or row["source"] != "GMS":
            raise ValueError(f"row {i}: invalid source or duplicate/invalid variant")
        if any(row[m] not in ("0", "1") for m in metrics) or int(row["elapsed_ms"]) <= 0:
            raise ValueError(f"row {i}: invalid review or time")
        pairs[key][variant] = row
    if not pairs:
        raise ValueError("no trials")
    for key, pair in pairs.items():
        if len(pair) != 2 or any(pair["v1"][k] != pair["v2"][k]
                                 for k in ("model", "input_hash", "controls_hash")):
            raise ValueError(f"{key}: incomplete or unmatched pair")
    result = {}
    for m in metrics + ["elapsed_ms"]:
        scores = []
        for variant in ("v1", "v2"):
            values = [int(p[variant][m]) for p in pairs.values()]
            scores.append(statistics.median(values) if m == "elapsed_ms"
                          else 100 * statistics.mean(values))
        result[m] = (*scores, scores[1] - scores[0])
    return len(pairs), result


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != columns:
            raise ValueError("expected " + ",".join(columns))
        count, summary = compare(reader)
    print("pairs", count)
    print("metric v1 v2 delta (%, %p or ms)")
    for name, values in summary.items():
        print(name, *(round(x, 2) for x in values))
