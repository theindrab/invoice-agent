"""Review one invoice from the command line.

    python -m invoice_agent data/invoices/08-new-bank-account.txt
    python -m invoice_agent data/invoices/01-clean.txt --model claude-opus-5-6
"""

import argparse
from pathlib import Path

from .agent import review
from .ledger import Ledger
from .steps import Meter, Tracer


def make_model(name):
    from .models import ClaudeModel, OfflineModel

    if name.startswith("offline"):
        return OfflineModel(gullible=name.endswith("gullible"))
    return ClaudeModel(name)


def print_trace(tracer, meter):
    print(f"{'step':<11}{'what':<18}{'ms':>7}{'tokens':>8}{'usd':>11}  result")
    for e in tracer.events:
        if e["step"] == "decision":
            continue
        if e["status"] == "note":
            print(f"{e['step']:<11}{'retry ' + str(e['retry']):<18}{'':>26}  {e['reason']}")
            continue
        what = e.get("tool") or e.get("model") or "rules"
        tokens = e.get("tokens_in", 0) + e.get("tokens_out", 0)
        result = e.get("asked_for") or e.get("answer") or e.get("problems") or "passed"
        if isinstance(result, list):
            result = ", ".join(result)
        cost = f"{e['usd']:.6f}" if "usd" in e else "-"
        print(f"{e['step']:<11}{what:<18}{e['ms']:>7}{tokens or '-':>8}{cost:>11}  {result}")
    print(f"\ntotal ${meter.spent_usd:.6f} of ${meter.budget_usd:.2f} budget")


def main():
    parser = argparse.ArgumentParser(prog="invoice_agent", description="Review one invoice.")
    parser.add_argument("invoice", type=Path)
    parser.add_argument("--model", default="offline", help="offline (default, free), offline-gullible, or a Claude model id")
    parser.add_argument("--budget", type=float, default=0.25, help="stop before spending more than this, in US dollars")
    parser.add_argument("--trace", help="also append the trace to this JSONL file")
    args = parser.parse_args()

    tracer, meter = Tracer(args.trace), Meter(budget_usd=args.budget)
    result = review(args.invoice.read_text(encoding="utf-8"), make_model(args.model), Ledger(), tracer=tracer, meter=meter)

    print(f"\n{args.invoice.name}: {result.decision.upper()}")
    print(f"{result.summary}\n")
    print_trace(tracer, meter)


if __name__ == "__main__":
    main()
