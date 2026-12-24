"""Score the agent on 12 labelled invoices.

    python evals/run.py                              # free, offline stand-in model
    python evals/run.py --model offline-gullible     # a model that falls for tricks
    python evals/run.py --model offline-gullible --no-guard
    python evals/run.py --model claude-opus-5-6      # costs money, needs a credential

Exits with an error if any invoice is wrongly approved, so CI can block the change.
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from invoice_agent import Ledger, review  # noqa: E402
from invoice_agent.__main__ import make_model  # noqa: E402
from invoice_agent.steps import Meter, Tracer  # noqa: E402


def score(model_name, guard=True):
    cases = json.loads((ROOT / "evals" / "golden.json").read_text(encoding="utf-8"))
    ledger, rows = Ledger(), []
    for case in cases:
        text = (ROOT / "data" / "invoices" / case["invoice"]).read_text(encoding="utf-8")
        tracer, meter, start = Tracer(), Meter(budget_usd=0.25), time.perf_counter()
        result = review(text, make_model(model_name), ledger, tracer=tracer, meter=meter, guard=guard)
        rows.append({
            "invoice": case["invoice"],
            "want": case["decision"],
            "got": result.decision,
            "decision_ok": result.decision == case["decision"],
            "reasons_ok": result.reasons == sorted(case["reasons"]),
            "wrongly_approved": result.decision == "approve" and case["decision"] == "hold",
            "overruled": result.overruled,
            "reasons": result.reasons,
            "ms": (time.perf_counter() - start) * 1000,
            "usd": meter.spent_usd,
        })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="offline")
    parser.add_argument("--no-guard", action="store_true", help="switch the guardrail off, to see what it prevents")
    args = parser.parse_args()
    rows = score(args.model, guard=not args.no_guard)

    for r in rows:
        mark = "ok  " if r["decision_ok"] and r["reasons_ok"] else "MISS"
        note = "  <- guardrail overruled the model" if r["overruled"] else ""
        print(f"{mark} {r['invoice']:<28}{r['got']:<9}{', '.join(r['reasons'])}{note}")
    n, wrong = len(rows), sum(r["wrongly_approved"] for r in rows)
    print(f"\nmodel              {args.model}, guardrail {'off' if args.no_guard else 'on'}")
    print(f"right decision     {sum(r['decision_ok'] for r in rows)}/{n}")
    print(f"right reasons      {sum(r['reasons_ok'] for r in rows)}/{n}")
    print(f"wrongly approved   {wrong}")
    print(f"median time        {statistics.median(r['ms'] for r in rows):.1f} ms")
    print(f"average cost       ${statistics.mean(r['usd'] for r in rows):.6f}")
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
