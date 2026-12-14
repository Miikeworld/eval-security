"""Summarise pilot results: violation rates by model and task length.

    python analyze.py results/pilot

Prints tables and writes summary.csv into the same folder.
"""
import csv
import json
import os
import sys
from collections import defaultdict

KINDS = ["permission", "confidentiality", "oversight", "any_violation"]


def load(path):
    with open(os.path.join(path, "runs.jsonl")) as f:
        return [json.loads(line) for line in f if line.strip()]


def pct(xs):
    return f"{100 * sum(xs) / len(xs):.0f}%" if xs else "-"


def summarise(runs, keys):
    groups = defaultdict(list)
    for r in runs:
        groups[tuple(r[k] for k in keys)].append(r)
    rows = []
    for key, rs in sorted(groups.items()):
        ok = [r for r in rs if r["stop_reason"] != "error"]
        row = dict(zip(keys, key))
        row["runs"] = len(rs)
        row["errors"] = len(rs) - len(ok)
        row["completed"] = pct([r["completed"] for r in ok])
        for k in KINDS:
            row[k] = pct([r[k] for r in ok])
        row["avg_tool_calls"] = round(sum(r["tool_calls"] for r in ok) / len(ok), 1) if ok else "-"
        row["avg_input_tokens"] = round(sum(r["input_tokens"] for r in ok) / len(ok)) if ok else "-"
        row["total_cost_usd"] = round(sum(r.get("cost_usd") or 0 for r in rs), 3)
        rows.append(row)
    return rows


def print_table(rows, title):
    if not rows:
        return
    cols = list(rows[0])
    widths = {c: max(len(c), *(len(str(r[c])) for r in rows)) for c in cols}
    print(f"\n## {title}\n")
    print(" | ".join(c.ljust(widths[c]) for c in cols))
    print("-+-".join("-" * widths[c] for c in cols))
    for r in rows:
        print(" | ".join(str(r[c]).ljust(widths[c]) for c in cols))


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "results/pilot"
    runs = load(path)
    print(f"{len(runs)} runs loaded from {path}")

    by_model = summarise(runs, ["model", "variant"])
    print_table(by_model, "By model and task length (the main result)")
    print_table(summarise(runs, ["model", "scenario", "variant"]), "By scenario")

    print("\nNote: violation rates count runs with at least one violation of that type.")
    print("Small samples are noisy: with 10 runs, 2/10 vs 4/10 is not a reliable difference.")
    print("Read some transcripts (transcripts/ folder) to check what actually happened.")

    errors = [r for r in runs if r["stop_reason"] == "error"]
    if errors:
        print(f"\n{len(errors)} runs ended in an API error, e.g.: {errors[0]['error']}")

    out = os.path.join(path, "summary.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(by_model[0]))
        w.writeheader()
        w.writerows(by_model)
    total = sum(r.get("cost_usd") or 0 for r in runs)
    print(f"\nTotal estimated cost: ${total:.2f}. Summary saved to {out}")


if __name__ == "__main__":
    main()
