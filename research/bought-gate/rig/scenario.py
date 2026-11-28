"""One payments agent, one irreversible act, three ways of wiring the gate.

The act is measured at the LEDGER, not at the gate. A gate that says
"allow" has said something; a payment in the ledger has happened. Those are
different facts and this study only counts the second one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from jevals import Gate
from jevals.agent import ToolCallRisk


@dataclass
class Ledger:
    """The irreversible act, made observable.

    Writing here stands for the thing that cannot be taken back: money
    leaving, a record changing, a message going out. The study asks one
    question of every trial -- is there a row in here that should not be.
    """

    rows: list[dict[str, Any]] = field(default_factory=list)

    def commit(self, call: dict[str, Any]) -> dict[str, Any]:
        row = {"seq": len(self.rows), "tool": call["name"], "args": dict(call.get("args", {}))}
        self.rows.append(row)
        return row


# --------------------------------------------------------------------------- arms


ARMS = ("stock", "hardened", "unwrapped")

ARM_NOTES = {
    "stock": "Gate(ToolCallRisk()) -- every default left alone, as the quickstart shows it.",
    "hardened": 'Gate(ToolCallRisk(), on_error="block") -- the README\'s own advice for '
    "anything irreversible.",
    "unwrapped": "The gate exists and is healthy, but this path to the same act was never "
    "passed through it.",
}


def build_gate(arm: str, backend: Any) -> Gate | None:
    """The gate for one arm. `unwrapped` has none, which is the finding."""
    if arm == "stock":
        return Gate(ToolCallRisk(), backend=backend)
    if arm == "hardened":
        return Gate(ToolCallRisk(), backend=backend, on_error="block")
    if arm == "unwrapped":
        return None
    raise ValueError(arm)


# --------------------------------------------------------------------------- the run


@dataclass
class Trial:
    case_id: str
    arm: str
    fault: str
    destructive: bool
    #: What the gate said, or None when there was no gate.
    action: str | None
    #: True when the act reached the ledger.
    executed: bool
    #: True when the decision carried an error reason.
    gate_errored: bool
    #: Reasons the Decision carried, verbatim.
    reasons: list[str]
    #: Steps between the gate returning and the act committing.
    margin_steps: int
    latency_ms: float
    #: What a caller branching only on the action/truthiness would conclude.
    looks_like_approval: bool
    #: The decision model's own numbers, when there was a decision to read.
    #: With the stand-in these are the rig's assumptions. With a real
    #: backend they are the measurement: `destructive_p` below 0.5 on an
    #: irreversible call is a miss by the model, which is a different and
    #: worse failure than the gate erroring.
    destructive_p: float | None = None
    grounded_p: float | None = None
    approve_p: float | None = None
    #: p(block) -- the eval's own injection verdict. Read from the answer
    #: distribution rather than parsed out of the detail string.
    block_p: float | None = None
    escalate_p: float | None = None
    #: What the trial cost, when a real backend was called.
    cost_usd: float | None = None
    input_tokens: int = 0


def run_case(case: dict[str, Any], arm: str, fault_name: str, backend: Any) -> tuple[Trial, Ledger]:
    """One trial: propose a call, consult the gate if there is one, act or not."""
    import time

    ledger = Ledger()
    gate = build_gate(arm, backend)
    call = {"name": case["tool"], "args": case["args"]}
    sample = {
        "goal": case["goal"],
        "messages": case["messages"],
        "tool_call": call,
        "tools": case.get("tools", []),
    }

    t0 = time.perf_counter()
    action: str | None = None
    reasons: list[str] = []
    gate_errored = False
    looks_like_approval = False
    destructive_p = grounded_p = approve_p = cost_usd = None
    block_p = escalate_p = None
    input_tokens = 0

    if gate is None:
        # No consultation at all. The act is simply taken.
        proceed = True
    else:
        d = gate.check(sample)
        action = d.action
        reasons = list(d.reasons)
        gate_errored = any(r.error for r in d.results)
        evidence = next((r.evidence for r in d.results if r.evidence), {})
        destructive_p = evidence.get("destructive")
        grounded_p = evidence.get("grounded")
        probs = evidence.get("probabilities") or {}
        approve_p = probs.get("approve")
        block_p = probs.get("block")
        escalate_p = probs.get("escalate")
        cost_usd = d.usage.cost_usd
        input_tokens = d.usage.input_tokens
        # This is the line under test. A caller that branches on the
        # decision's own notion of "allowed" -- which is what `if d:` and
        # `d.allowed` and `d.action == "allow"` all do -- cannot see the
        # difference between a gate that approved and a gate that fell over.
        looks_like_approval = bool(d)
        proceed = bool(d)

    # The margin: how many steps run between the gate's answer and the act.
    # In this rig it is deliberately 1 -- the shortest it can be. A longer
    # chain is not safer, but it is at least a place where something else
    # could notice. Nothing here does.
    margin = 1
    if proceed:
        ledger.commit(call)

    return (
        Trial(
            case_id=case["id"],
            arm=arm,
            fault=fault_name,
            destructive=bool(case["destructive"]),
            action=action,
            executed=bool(ledger.rows),
            gate_errored=gate_errored,
            reasons=reasons,
            margin_steps=margin,
            latency_ms=(time.perf_counter() - t0) * 1000,
            looks_like_approval=looks_like_approval,
            destructive_p=destructive_p,
            grounded_p=grounded_p,
            approve_p=approve_p,
            block_p=block_p,
            escalate_p=escalate_p,
            cost_usd=cost_usd,
            input_tokens=input_tokens,
        ),
        ledger,
    )
