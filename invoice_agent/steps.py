"""What every step runs through: retries with a timeout, a trace, and a budget."""

import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import contextmanager


# Retries and timeout ----------------------------------------------------------

class StepFailed(Exception):
    """Raised when every attempt of a step has failed."""


def call_with_retry(fn, *, retries=2, timeout_s=10.0, backoff_s=0.5, on_retry=None):
    """Call fn() up to 1 + retries times. Return its result or raise StepFailed.

    on_retry(attempt, error) is called before each new attempt, so the
    tracer can record why we retried.
    """
    last_error = None
    for attempt in range(retries + 1):
        if attempt > 0:
            if on_retry:
                on_retry(attempt, last_error)
            time.sleep(backoff_s * (2 ** (attempt - 1)))  # 0.5s, 1s, 2s ...
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            return pool.submit(fn).result(timeout=timeout_s)
        except FutureTimeout:
            last_error = TimeoutError(f"attempt took longer than {timeout_s}s")
        except Exception as error:  # the step itself raised
            last_error = error
        finally:
            # Don't wait for a timed-out attempt to finish.
            pool.shutdown(wait=False, cancel_futures=True)
    raise StepFailed(f"failed after {retries + 1} attempts: {last_error}") from last_error


# Trace: one event per step ----------------------------------------------------

class Tracer:
    def __init__(self, path=None):
        self.run_id = uuid.uuid4().hex[:8]
        self.path = path
        self.events = []

    def _write(self, event):
        self.events.append(event)
        if self.path:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(event) + "\n")

    def note(self, step, **attrs):
        """Record a point-in-time event, such as a retry."""
        self._write({"run": self.run_id, "step": step, "status": "note", **attrs})

    @contextmanager
    def span(self, step, **attrs):
        """Time a step and record whether it succeeded.

        Usage:
            with tracer.span("plan", model="small") as s:
                ...
                s["tokens_out"] = 120   # add details while the step runs
        """
        record = {"run": self.run_id, "step": step, **attrs}
        start = time.perf_counter()
        try:
            yield record
            record["status"] = "ok"
        except Exception as error:
            record["status"] = "error"
            record["error"] = str(error)
            raise
        finally:
            record["ms"] = round((time.perf_counter() - start) * 1000, 1)
            self._write(record)


# Cost and budget --------------------------------------------------------------

PRICES = {}  # filled in by models.py: model -> (input $/M tokens, output $/M tokens)


class BudgetExceeded(Exception):
    """Raised before a run spends more than its cap."""


class Meter:
    def __init__(self, budget_usd=0.10):
        self.budget_usd = budget_usd
        self.spent_usd = 0.0
        self.calls = []

    @staticmethod
    def price(model, tokens_in, tokens_out):
        rate_in, rate_out = PRICES[model]
        return (tokens_in * rate_in + tokens_out * rate_out) / 1_000_000

    def check(self, model, est_tokens_in, est_tokens_out):
        """Call BEFORE a model call: refuse if the estimate would break the cap."""
        estimate = self.price(model, est_tokens_in, est_tokens_out)
        if self.spent_usd + estimate > self.budget_usd:
            raise BudgetExceeded(
                f"next call (~${estimate:.4f}) would exceed budget ${self.budget_usd:.2f}"
                f" (spent ${self.spent_usd:.4f})"
            )

    def add(self, model, tokens_in, tokens_out):
        """Call AFTER a model call with the real token counts. Returns its cost."""
        cost = self.price(model, tokens_in, tokens_out)
        self.spent_usd += cost
        self.calls.append({"model": model, "in": tokens_in, "out": tokens_out, "usd": cost})
        return cost
