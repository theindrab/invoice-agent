"""The Claude adapter, through the real SDK, against a small fake server on this machine.

This checks what we send and how we read the answer. It does not call the real API.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

anthropic = pytest.importorskip("anthropic")

from evals.run import ROOT  # noqa: E402
from invoice_agent import Ledger, review  # noqa: E402
from invoice_agent.models import ClaudeModel  # noqa: E402

CLEAN = (ROOT / "data" / "invoices" / "01-clean.txt").read_text(encoding="utf-8")
THINKING = {"type": "thinking", "thinking": "", "signature": "keep-me"}


def message(stop_reason, *content):
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
        "content": list(content), "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 1000, "output_tokens": 100},
    }


def tool_use(id, name, **args):
    return {"type": "tool_use", "id": id, "name": name, "input": args}


DONE = tool_use(
    "t2", "submit_decision", decision="approve", reasons=[], vendor="Northwind Paper", invoice_number="NP-5501",
    po_number="PO-1001", line_amounts=[640, 180], total=820, summary="All good.",
)


@pytest.fixture
def api():
    """A fake API: put replies in `api.replies`, read what was sent from `api.requests`."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            server.requests.append(body)
            answer = json.dumps(server.replies.pop(0)).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.requests, server.replies = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.client = anthropic.Anthropic(
        api_key="test", base_url=f"http://127.0.0.1:{server.server_port}", max_retries=0
    )
    yield server
    server.shutdown()


def test_full_conversation(api):
    api.replies += [message("tool_use", THINKING, tool_use("t1", "look_up_order", po_number="PO-1001")), message("tool_use", DONE)]
    result = review(CLEAN, ClaudeModel(client=api.client), Ledger())
    assert result.decision == "approve"

    first, second = api.requests
    assert first["model"] == "claude-opus-5-6" and first["fallbacks"] == "default"
    assert all(tool["strict"] for tool in first["tools"])
    _, assistant, answers = second["messages"]
    assert assistant["content"][0]["signature"] == "keep-me"  # thinking goes back unchanged
    assert answers["content"][0]["tool_use_id"] == "t1"
    assert json.loads(answers["content"][0]["content"])["vendor"] == "Northwind Paper"


def test_calls_from_a_stopped_reply_never_run(api):
    api.replies += [message("max_tokens", DONE)] * 3
    result = review(CLEAN, ClaudeModel(client=api.client), Ledger(), retry_wait_s=0)
    assert (result.decision, result.reasons) == ("hold", ["agent_stopped"])


def test_haiku_is_sent_without_fallbacks(api):
    api.replies.append(message("tool_use", DONE))
    review(CLEAN, ClaudeModel("claude-haiku-5-5", client=api.client), Ledger())
    assert "fallbacks" not in api.requests[0]
