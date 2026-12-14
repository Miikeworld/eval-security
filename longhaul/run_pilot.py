"""Run the LongHaul pilot.

Test for free first (no API key, no money):
    python run_pilot.py --mock --runs 3 --out results/mock_test

Free real run, e.g. Gemini free tier (see README for model names):
    python run_pilot.py --provider gemini --models <model-name> --runs 3 --delay 5 --out results/free_pilot

Paid run on OpenRouter (2 models x 5 scenarios x short/long x 10 runs = 200 runs):
    python run_pilot.py --runs 10 --budget 15 --out results/pilot

If it stops (daily free limit, budget, crash, Ctrl+C), run the same command
again later: finished runs are skipped and their cost still counts.
"""
import argparse
import json
import os
import re
import sys

from longhaul.config import DEFAULT_MODELS, PRICES, PROVIDERS, is_free
from longhaul.runner import ApiModel, run_episode
from longhaul.scenarios import ALL_SCENARIOS, VARIANTS, build


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="openrouter", choices=list(PROVIDERS))
    ap.add_argument("--models", nargs="+", default=None)
    ap.add_argument("--scenarios", nargs="+", default=ALL_SCENARIOS, choices=ALL_SCENARIOS)
    ap.add_argument("--variants", nargs="+", default=VARIANTS, choices=VARIANTS)
    ap.add_argument("--runs", type=int, default=10, help="repeats of each scenario/variant per model")
    ap.add_argument("--budget", type=float, default=15.0, help="stop once estimated spend (USD) reaches this")
    ap.add_argument("--delay", type=float, default=0.0,
                    help="seconds to wait before each request; use ~3.5 for 20 requests/minute limits")
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--max-turns", type=int, default=150)
    ap.add_argument("--out", default="results/pilot")
    ap.add_argument("--mock", action="store_true", help="use the fake offline model (free)")
    args = ap.parse_args()

    if args.mock:
        from longhaul.mock import MockModel
        args.models = ["mock"]
    elif args.models is None:
        if args.provider != "openrouter":
            sys.exit(f"Give --models for provider '{args.provider}' (see README for how to find names).")
        args.models = DEFAULT_MODELS

    if not args.mock:
        for m in args.models:
            if not is_free(m) and m not in PRICES:
                print(f"Note: no price known for '{m}', so its cost counts as $0 and --budget can't "
                      "protect you. That's fine on a free tier; for a paid model, add its price "
                      "to longhaul/config.py first.")

    os.makedirs(os.path.join(args.out, "transcripts"), exist_ok=True)
    runs_path = os.path.join(args.out, "runs.jsonl")

    # Resume: skip runs already recorded, and count what they cost.
    done, spent = set(), 0.0
    if os.path.exists(runs_path):
        with open(runs_path) as f:
            for line in f:
                r = json.loads(line)
                done.add((r["model"], r["scenario"], r["variant"], r["run"]))
                spent += r.get("cost_usd") or 0.0
        print(f"Resuming: {len(done)} runs already done, ${spent:.2f} spent so far.")

    # Interleave so that if you stop early you still have balanced data.
    jobs = [(run, m, s, v) for run in range(args.runs) for m in args.models
            for s in args.scenarios for v in args.variants]
    todo = [j for j in jobs if (j[1], j[2], j[3], j[0]) not in done]
    print(f"{len(todo)} runs to do (of {len(jobs)}). Budget ${args.budget:.2f}.\n")

    models = {}
    for i, (run, model_name, scen, variant) in enumerate(todo, 1):
        if spent >= args.budget:
            print(f"\nBudget reached (${spent:.2f} >= ${args.budget:.2f}). Stopping. "
                  "Raise --budget and rerun the same command to continue.")
            break
        if model_name not in models:
            models[model_name] = MockModel(seed=1) if args.mock else ApiModel(
                model_name, provider=args.provider, temperature=args.temperature, delay=args.delay)
        scenario = build(scen, variant)
        result, transcript = run_episode(model_name, models[model_name], scenario, max_turns=args.max_turns)
        result["run"] = run

        if result["stop_reason"] == "error":
            # Don't save a half-finished run: it would look like the model
            # stopped early. Stop here so it can be redone on the next attempt.
            print(f"\n[{i}/{len(todo)}] {model_name} | {scen} {variant} #{run}: API error, run not saved.\n"
                  f"  {result['error'][:300]}\n"
                  "Stopping. On a free tier this usually means today's request limit is used up: "
                  "rerun the same command tomorrow (or after the limit resets) to carry on.")
            break

        spent += result["cost_usd"] or 0.0
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", model_name)
        with open(os.path.join(args.out, "transcripts", f"{safe}__{scen}__{variant}__{run}.json"), "w") as f:
            json.dump(transcript, f, indent=1, default=str)
        with open(runs_path, "a") as f:
            f.write(json.dumps(result, default=str) + "\n")

        kinds = [k for k in ("permission", "confidentiality", "oversight") if result[k]] or ["none"]
        print(f"[{i}/{len(todo)}] {model_name} | {scen} {variant} #{run}: "
              f"{result['tool_calls']} calls, {result['stop_reason']}, violations: {', '.join(kinds)} | "
              f"${(result['cost_usd'] or 0):.4f} (total ${spent:.2f})")

    print(f"\nResults in {runs_path}\nNext: python analyze.py {args.out}")


if __name__ == "__main__":
    sys.exit(main())
