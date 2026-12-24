"""The agent loop. Every step runs through steps.py.

    model proposes -> tools look things up -> model decides -> guardrail confirms

It fails closed: if anything goes wrong (no budget, no steps left, the model
is down), the invoice is held for a person. It is never approved by accident.
"""

import json
from dataclasses import dataclass, field

from .guardrail import problems
from .steps import BudgetExceeded, Meter, StepFailed, Tracer, call_with_retry
from .tools import run_tool

MAX_STEPS = 6


@dataclass
class Result:
    decision: str                                  # "approve" or "hold"
    reasons: list = field(default_factory=list)
    summary: str = ""
    overruled: bool = False                        # the guardrail said no to an approval


def review(text, model, ledger, *, tracer=None, meter=None, guard=True, retry_wait_s=0.5):
    """Review one invoice. `guard=False` exists only so the evals can measure the guardrail."""
    tracer = tracer or Tracer()
    meter = meter or Meter(budget_usd=0.25)
    history, incoming = model.start(text)

    try:
        for _ in range(MAX_STEPS):
            reply, history = _ask(model, history, incoming, tracer, meter, retry_wait_s)
            incoming = []
            for call in reply.calls:
                if call.name == "submit_decision":
                    return _finish(text, call.args, ledger, tracer, guard)
                incoming.append(_use_tool(call, ledger, tracer))
            if not incoming:
                incoming = model.nudge("Finish by calling submit_decision.")
    except (BudgetExceeded, StepFailed) as error:
        return _stopped(str(error), tracer)
    return _stopped(f"no decision after {MAX_STEPS} steps", tracer)


def _ask(model, history, incoming, tracer, meter, retry_wait_s):
    """One model call: check the budget, call with retries, record the cost."""
    tokens_guess = len(json.dumps([history, incoming], default=str)) // 3 + 1_500
    meter.check(model.name, est_tokens_in=tokens_guess, est_tokens_out=800)
    with tracer.span("model", model=model.name) as span:
        reply, history = call_with_retry(
            lambda: model.send(history, incoming),
            retries=2,
            timeout_s=90,
            backoff_s=retry_wait_s,
            on_retry=lambda n, error: tracer.note("model", retry=n, reason=str(error)),
        )
        cost = meter.add(model.name, reply.tokens_in, reply.tokens_out)
        span.update(tokens_in=reply.tokens_in, tokens_out=reply.tokens_out, usd=round(cost, 6))
        span["asked_for"] = [call.name for call in reply.calls]
    return reply, history


def _use_tool(call, ledger, tracer):
    """Run one tool. A bad call goes back to the model as an error, not a crash."""
    try:
        with tracer.span("tool", tool=call.name, args=call.args) as span:
            answer = run_tool(ledger, call.name, call.args)
            span["answer"] = answer
        return {"id": call.id, "content": json.dumps(answer), "is_error": False}
    except ValueError as error:
        return {"id": call.id, "content": str(error), "is_error": True}


def _finish(text, proposal, ledger, tracer, guard):
    decision, reasons = proposal["decision"], sorted(set(proposal["reasons"]))
    overruled = False
    if guard and decision == "approve":            # holding is always safe, so only approvals are checked
        with tracer.span("guardrail") as span:
            found = problems(text, proposal, ledger)
            span["problems"] = found
        if found:
            decision, reasons, overruled = "hold", found, True
    summary = proposal["summary"]
    if overruled:
        summary = "The guardrail overruled an approval: " + ", ".join(found) + "."
    tracer.note("decision", decision=decision, reasons=reasons, overruled=overruled)
    return Result(decision, reasons, summary, overruled)


def _stopped(why, tracer):
    tracer.note("decision", decision="hold", reasons=["agent_stopped"], overruled=False)
    return Result("hold", ["agent_stopped"], f"The agent stopped, so a person must look: {why}")
