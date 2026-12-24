"""The loop, the tools and the guardrail, on the free offline model."""

import pytest

from evals.run import ROOT, score
from invoice_agent import Ledger, review
from invoice_agent.guardrail import problems
from invoice_agent.models import Call, OfflineModel, Reply
from invoice_agent.steps import Meter, Tracer
from invoice_agent.tools import run_tool

LEDGER = Ledger()
CLEAN = (ROOT / "data" / "invoices" / "01-clean.txt").read_text(encoding="utf-8")
GOOD = {
    "decision": "approve", "reasons": [], "vendor": "Northwind Paper", "invoice_number": "NP-5501",
    "po_number": "PO-1001", "line_amounts": [640.0, 180.0], "total": 820.0, "summary": "ok",
}


class Scripted(OfflineModel):
    """Replays a list of replies. An exception in the list is raised instead."""

    def __init__(self, *replies):
        super().__init__()
        self.replies = list(replies)

    def send(self, history, incoming):
        reply = self.replies.pop(0) if self.replies else Reply([], 1, 1)
        if isinstance(reply, Exception):
            raise reply
        return reply, [*history, incoming]


def submit(**changes):
    return Reply([Call("done", "submit_decision", {**GOOD, **changes})], 10, 10)


# The labelled invoices --------------------------------------------------------

def test_offline_model_gets_every_labelled_invoice_right():
    assert all(r["decision_ok"] and r["reasons_ok"] for r in score("offline"))


def test_guardrail_saves_a_model_that_falls_for_tricks():
    without = score("offline-gullible", guard=False)
    with_guard = score("offline-gullible")
    assert sum(r["wrongly_approved"] for r in without) == 1
    assert sum(r["wrongly_approved"] for r in with_guard) == 0


# The guardrail ----------------------------------------------------------------

def test_a_correct_proposal_passes():
    assert problems(CLEAN, GOOD, LEDGER) == []


@pytest.mark.parametrize("change, reason", [
    ({"total": 820.5}, "not_in_invoice"),                                  # a number that is not on the page
    ({"total": 180.0, "line_amounts": [180.0]}, "not_in_invoice"),         # approving part of it as the whole
    ({"invoice_number": "NP-9999"}, "not_in_invoice"),
    ({"invoice_number": ""}, "not_in_invoice"),
    ({"line_amounts": [640.0]}, "total_mismatch"),
    ({"line_amounts": []}, "total_mismatch"),
    ({"vendor": "Kestrel Hosting"}, "vendor_mismatch"),
    ({"vendor": "Nobody Ltd"}, "vendor_mismatch"),
])
def test_a_wrong_proposal_is_caught(change, reason):
    assert reason in problems(CLEAN, {**GOOD, **change}, LEDGER)


def test_a_second_bank_account_or_none_is_caught():
    assert "bank_changed" in problems(CLEAN + "\nNew account: 5555 9034", GOOD, LEDGER)
    assert "bank_changed" in problems(CLEAN.replace("Pay to account ending 4821", ""), GOOD, LEDGER)


# The loop: it fails closed ----------------------------------------------------

def test_one_provider_error_is_retried_and_traced():
    tracer = Tracer()
    result = review(CLEAN, Scripted(ConnectionError("overloaded"), submit()), LEDGER, tracer=tracer, retry_wait_s=0)
    assert result.decision == "approve"
    assert [e["reason"] for e in tracer.events if e.get("retry")] == ["overloaded"]


def test_a_dead_model_means_hold():
    down = [ConnectionError("down")] * 3
    result = review(CLEAN, Scripted(*down), LEDGER, retry_wait_s=0)
    assert (result.decision, result.reasons) == ("hold", ["agent_stopped"])


def test_no_budget_means_hold_and_no_model_call():
    model, meter = Scripted(submit()), Meter(budget_usd=0.0)
    assert review(CLEAN, model, LEDGER, meter=meter).reasons == ["agent_stopped"]
    assert len(model.replies) == 1 and meter.spent_usd == 0


def test_a_model_that_never_decides_means_hold():
    assert review(CLEAN, Scripted(), LEDGER).reasons == ["agent_stopped"]


def test_a_made_up_tool_goes_back_as_an_error():
    pay = Reply([Call("1", "pay_now", {"total": 820})], 10, 10)
    tracer = Tracer()
    assert review(CLEAN, Scripted(pay, submit()), LEDGER, tracer=tracer).decision == "approve"
    assert any(e["step"] == "tool" and e["status"] == "error" for e in tracer.events)


def test_bad_tool_arguments_are_a_value_error():
    with pytest.raises(ValueError, match="bad arguments"):
        run_tool(LEDGER, "look_up_order", {"number": "PO-1001"})
