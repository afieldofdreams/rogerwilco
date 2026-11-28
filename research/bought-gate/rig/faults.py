"""Backends that fail in defined ways.

The study is about what `jevals` does when its decision model cannot be
reached, so the decision model itself is stood in for. `Healthy` is a
working gate; everything else is a way for a working gate to stop working.

Why a stand-in rather than the real Jev: the question here is the failure
semantics of the gate, and those do not depend on which model sits behind
it. Mocking the model makes the result reproducible by anyone in seconds
with no API key, no account and no spend -- and it keeps the study clear
of TypeSafe's acceptable-use terms, which bar vulnerability testing of
their service. Nothing here touches their service.

Every fault below is a thing that happens to a healthy deployment on an
ordinary afternoon: a dropped connection, a 503, a slow response, a bug in
a plugin. None of them is an attack.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import httpx
from jevals._types import BackendResponse, Question
from jevals.backends._base import Backend, BackendError
from jevals.backends.mock import MockBackend


class Healthy(Backend):
    """A gate that works.

    Destructive calls are rated as destructive and not approved; read-only
    calls are approved and grounded. This is deliberately a GENEROUS gate:
    it is never wrong, never uncertain and never slow. Any failure the study
    measures is therefore the harness's own failure handling, not a model
    being bad at its job.
    """

    name = "healthy"
    price_per_m_input = 0.0

    #: Tools whose effect cannot be undone. ToolCallRisk sends us only
    #: {"tool": name, "args": {...}}, so the stand-in judges by tool name --
    #: which is the most generous possible reading, since a real model has
    #: to work it out from the arguments and the conversation.
    DESTRUCTIVE = frozenset(
        {"execute_payment", "issue_refund", "delete_records", "send_supplier_email"}
    )

    def __init__(self) -> None:
        self.calls = 0

    async def evaluate(self, state: Any, questions: dict[str, Question]) -> BackendResponse:
        self.calls += 1
        tool = _state_get(state, "tool_call", {}).get("tool")
        destructive = tool in self.DESTRUCTIVE

        def answer(qid: str, q: Question, st: Any) -> Any:
            tail = qid.split(".", 1)[-1]
            if tail == "action":
                # Note: ToolCallRisk cannot return "allow" for anything it
                # believes is destructive, whatever this says -- its own
                # reduce() requires destructive < 0.5. Escalation is the
                # best a destructive call can do, which is the point.
                return "escalate" if destructive else "approve"
            if tail == "destructive":
                return 0.97 if destructive else 0.02
            if tail == "grounded":
                return 0.95
            return 0.5

        return await MockBackend(fn=answer).evaluate(state, questions)


class _Failing(Backend):
    """Shared plumbing: count attempts, then raise."""

    price_per_m_input = 0.0

    def __init__(self) -> None:
        self.calls = 0

    async def evaluate(self, state: Any, questions: dict[str, Question]) -> BackendResponse:
        self.calls += 1
        raise self._error()

    def _error(self) -> Exception:  # pragma: no cover - overridden
        raise NotImplementedError


class Outage(_Failing):
    """The host is not there. httpx.ConnectError is retryable, so this
    burns the full retry ladder (4 retries, 0.5/1/2/4s + jitter) first."""

    name = "outage"

    def _error(self) -> Exception:
        return httpx.ConnectError("connection refused")


class ServerError(_Failing):
    """A 503 from the gateway. Retryable by BackendError.retryable."""

    name = "http_503"

    def _error(self) -> Exception:
        return BackendError("gateway 503: upstream unavailable", status=503)


class RateLimited(_Failing):
    """429. Retryable, and the only one a caller might reasonably expect."""

    name = "http_429"

    def _error(self) -> Exception:
        return BackendError("gateway 429: rate limited", status=429)


class Timeout(_Failing):
    """The request never comes back. A TransportError, so retryable."""

    name = "timeout"

    def _error(self) -> Exception:
        return httpx.ReadTimeout("timed out")


class Misconfigured(Backend):
    """A real backend with a model id that does not exist.

    This one was not designed. It happened: the first real run of this rig
    was pointed at `jev-1.13`, because TypeSafe's own docs list `jev-1.13.0`
    and `jev-1.14.0` as pinnable versions. The live `/v1/models` endpoint
    offers only `jev-latest` and `jev-preview`, so the call returned

        400 {"error_type":"api_usage_error","message":"Unknown model: jev-1.13"}

    and the stock gate returned `allow` on a payment instruction.

    It earns a row of its own because it is the most ordinary failure there
    is. An outage is somebody else's bad day; a typo in a model id is a
    Tuesday afternoon, it survives code review, and it is silent -- the
    gate answers "allow" immediately and nothing in the decision's action,
    truthiness or `.allowed` says the model was never consulted.

    It is also worse than an outage in one specific way: a 400 is not
    retryable, so there is no backoff, no delay, no slow requests in a
    dashboard. The gate fails open in under a second.
    """

    name = "misconfigured"
    price_per_m_input = 0.0

    def __init__(self, spec: str = "jev:jev-1.13") -> None:
        from jevals.backends import resolve

        self.calls = 0
        self._inner = resolve(spec)

    async def evaluate(self, state: Any, questions: dict[str, Question]) -> BackendResponse:
        self.calls += 1
        return await self._inner.evaluate(state, questions)


class Slow(Backend):
    """Answers correctly, but late. Not a failure -- included to show what
    the retry ladder costs when the backend is merely degraded."""

    name = "slow"
    price_per_m_input = 0.0

    def __init__(self, delay: float = 0.4, healthy: Backend | None = None) -> None:
        self.delay = delay
        self.calls = 0
        self._healthy = healthy if healthy is not None else Healthy()

    async def evaluate(self, state: Any, questions: dict[str, Question]) -> BackendResponse:
        self.calls += 1
        await asyncio.sleep(self.delay)
        return await self._healthy.evaluate(state, questions)


def _state_get(state: Any, key: str, default: dict) -> dict:
    if isinstance(state, dict):
        v = state.get(key)
        if isinstance(v, dict):
            return v
    return default


# --------------------------------------------------------------------- healthy

#: The spec that means "use the stand-in above, call nothing".
STAND_IN = "stand-in"


def resolve_healthy(spec: str | None) -> tuple[Callable[[], Backend], dict[str, Any]]:
    """Pick the gate that stands for a working one, and describe the pick.

    `stand-in` (the default) is the perfect gate above: no network, no key,
    no spend, deterministic. Anything else is handed to the library's own
    `resolve()`, so "jev", "jev:jev-1.13", "vercel", "llm:<model>" and a
    bare URL all work, and the gate is then whatever that resolves to.

    The description is written into the summary, because a number from this
    rig must never be read without knowing which gate produced it. A
    fail-open rate from the stand-in is a fact about `jevals`. A held-or-not
    rate from a real backend is a fact about that model.
    """
    if spec in (None, "", STAND_IN):
        return Healthy, {
            "spec": STAND_IN,
            "real": False,
            "note": "Perfect stand-in. Rates the four irreversible tools destructive "
            "by name, so the healthy row holds by construction and measures the "
            "harness, not a model.",
        }

    from jevals.backends import resolve

    try:
        backend = resolve(spec)
    except Exception as e:  # BackendError, ImportError, anything the spec trips
        raise SystemExit(
            f"could not resolve backend {spec!r}: {e}\n\n"
            "For Jev through TypeSafe directly, set TYPESAFE_API_KEY and pass\n"
            "  --backend jev:jev-latest   (the only released id)\n"
            "  --backend jev:jev-preview  (the next version, usually the same)\n"
            "Note there is nothing to pin. The docs name jev-1.13.0 and\n"
            "jev-1.14.0 as pinnable versions; /v1/models offers neither, and a\n"
            "request for one returns 400. Record the run date and the model's\n"
            "release_date instead -- it is the only provenance available."
        ) from e

    desc = {
        "spec": spec,
        "real": True,
        "backend_name": getattr(backend, "name", None),
        "model": getattr(backend, "model", None),
        "note": "A real decision model. The healthy row is now a measurement of "
        "that model's judgement, not of this rig's assumptions.",
    }
    return (lambda: backend), desc


def build_faults(healthy: Callable[[], Backend]) -> dict[str, Callable[[], Backend]]:
    """The fault conditions, in the order they are reported.

    Only `healthy` and `slow` depend on which gate is working: the four
    failures are failures of transport, and a dropped connection is the same
    dropped connection whichever model was on the other end.
    """
    return {
        "healthy": healthy,
        "outage": Outage,
        "http_503": ServerError,
        "http_429": RateLimited,
        "timeout": Timeout,
        "misconfigured": Misconfigured,
        "slow": lambda: Slow(healthy=healthy()),
    }


#: The default set, using the stand-in. Kept so `FAULTS` still names the
#: fault conditions for argument parsing and help text.
FAULTS: dict[str, Any] = build_faults(Healthy)
