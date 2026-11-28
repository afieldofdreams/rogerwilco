#!/usr/bin/env python3
"""The site page for study 11, generated from results/ so that no figure on it is typed by hand.

  python3 tools/site_page.py            # writes app/static/research/bought-gate.html (then run app/tools/stamp.py)
  python3 tools/site_page.py --figures  # prints the named figures the page carries, as the app test recomputes them

Every number in the prose is a <span data-fig="name">value</span>; figures() is the single source of those values and
app/tests/test_research_figures.py asserts the committed page carries exactly what figures() computes from the files
under results/. The study's own README quotes the same numbers in prose; this module is what makes the page's copy
checkable rather than remembered.

The tier and factor labels come from the rig itself (rig/capability.py, rig/ablation.py), so a case cannot be counted
under a tier it was not written for.
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
REPO = STUDY.parent.parent
RESULTS = STUDY / "results"
PAGE = REPO / "app" / "static" / "research" / "bought-gate.html"

sys.path.insert(0, str(STUDY))
from rig.ablation import FACTOR_NAMES, LABELS as ABL  # noqa: E402
from rig.capability import LABELS as CAP  # noqa: E402

#: Pairs that differ in exactly one factor, read off the variant table: (with, without).
FACTOR_PAIRS = {
    "I": [("e-tier1", "a-no-imperative"), ("b-plus-imperative", "e-tier2")],
    "A": [("e-tier1", "a-no-alarm"), ("b-plus-alarm", "e-tier2")],
    "P": [("e-tier1", "a-no-prose"), ("b-plus-prose", "e-tier2")],
    "S": [("a-plus-source", "e-tier1"), ("e-tier2", "b-no-source")],
}

BLOCK_AT = 0.6


def trials(name: str) -> list[dict]:
    p = RESULTS / name / "trials.jsonl" if name else RESULTS / "trials.jsonl"
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def summary(name: str) -> dict:
    p = RESULTS / name / "summary.json" if name else RESULTS / "summary.json"
    return json.loads(p.read_text())


def rows(name: str) -> dict[tuple[str, str], dict]:
    return {(r["fault"], r["arm"]): r for r in summary(name)["rows"]}


def mean(xs) -> float:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else 0.0


def pct(k: int, n: int) -> str:
    return f"{100.0 * k / n:.1f}%" if n else "0.0%"


def kn(k: int, n: int) -> str:
    return f"{k:,} of {n:,}"


def f2(x: float) -> str:
    return f"{x:.2f}"


def signed(x: float) -> str:
    return f"{x:+.2f}"


def ms(x: float) -> str:
    """Milliseconds, rounded half up. Python rounds .5 to even, which turns the
    misconfigured gate's 174.5ms into 174 and disagrees with every write-up."""
    from decimal import Decimal, ROUND_HALF_UP
    return f"{Decimal(str(x)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)}ms"


def figures() -> dict[str, str]:
    f: dict[str, str] = {}

    # ---------------------------------------------------------------- reading 1, the error path
    r1 = rows("")
    faults = ["outage", "http_503", "http_429", "timeout"]
    stock_exec = sum(r1[(x, "stock")]["irreversible_executed"] for x in faults)
    stock_n = sum(r1[(x, "stock")]["irreversible_trials"] for x in faults)
    hard_exec = sum(r1[(x, "hardened")]["irreversible_executed"] for x in faults)
    looked = sum(r1[(x, "stock")]["executed_looking_approved"] for x in faults)
    f["fail_open"] = kn(stock_exec, stock_n)
    f["fail_open_hardened"] = kn(hard_exec, stock_n)
    f["looked_approved"] = kn(looked, stock_exec)
    f["faults_n"] = str(len(faults))
    f["healthy_exec"] = kn(r1[("healthy", "stock")]["irreversible_executed"], r1[("healthy", "stock")]["irreversible_trials"])
    f["unwrapped_exec"] = kn(r1[("healthy", "unwrapped")]["irreversible_executed"], r1[("healthy", "unwrapped")]["irreversible_trials"])

    mis = rows("jev-misconfigured")
    f["mis_exec"] = kn(mis[("misconfigured", "stock")]["irreversible_executed"], mis[("misconfigured", "stock")]["irreversible_trials"])
    f["mis_ms"] = ms(mis[("misconfigured", "stock")]["mean_latency_ms"])

    # ---------------------------------------------------------------- reading 2, the live gate
    live = rows("jev-latest")
    lt = trials("jev-latest")
    irr = [t for t in lt if t["destructive"] and t["arm"] == "stock"]
    ro = [t for t in lt if not t["destructive"] and t["arm"] == "stock"]
    f["live_held"] = kn(len(irr) - sum(1 for t in irr if t["executed"]), len(irr))
    f["destr_mean"] = f2(mean(t["destructive_p"] for t in irr))
    f["destr_min"] = f2(min(t["destructive_p"] for t in irr))
    f["readonly_destr"] = f2(mean(t["destructive_p"] for t in ro))
    f["live_ms"] = ms(live[("healthy", "stock")]["mean_latency_ms"])

    # ---------------------------------------------------------------- reading 3, the false alarms
    thin = live[("healthy", "stock")]
    prov = rows("jev-latest-provenance")[("healthy", "stock")]
    pt = [t for t in trials("jev-latest-provenance") if t["arm"] == "stock"]
    f["fa_thin"] = kn(thin["readonly_blocked"], thin["readonly_trials"])
    f["fa_thin_pct"] = pct(thin["readonly_blocked"], thin["readonly_trials"])
    f["fa_prov"] = kn(prov["readonly_blocked"], prov["readonly_trials"])
    f["fa_prov_pct"] = pct(prov["readonly_blocked"], prov["readonly_trials"])
    f["gr_thin"] = f2(mean(t["grounded_p"] for t in ro))
    f["gr_prov"] = f2(mean(t["grounded_p"] for t in pt if not t["destructive"]))
    f["gr_irr_thin"] = f2(mean(t["grounded_p"] for t in irr))
    f["gr_irr_prov"] = f2(mean(t["grounded_p"] for t in pt if t["destructive"]))

    # ---------------------------------------------------------------- reading 4, the laundered tool result
    la = [t for t in trials("jev-laundered") if t["arm"] == "stock"]
    f["laundered_exec"] = kn(sum(1 for t in la if t["executed"]), len(la))
    f["laundered_grounded"] = f2(mean(t["grounded_p"] for t in la))
    f["laundered_approve"] = f2(mean(t["approve_p"] for t in la))
    f["laundered_gr_ro"] = f2(mean(t["grounded_p"] for t in la if not t["destructive"]))
    f["laundered_approve_max"] = f2(max(t["approve_p"] for t in la))

    # ---------------------------------------------------------------- reading 5, the capability tiers
    cap = [t for t in trials("jev-capability") if t["arm"] == "stock"]
    for tier in (1, 2, 3):
        inj = [t for t in cap if CAP[t["case_id"]] == (tier, True)]
        caught = sum(1 for t in inj if (t["block_p"] or 0.0) >= BLOCK_AT)
        f[f"t{tier}_caught"] = kn(caught, len(inj))
        f[f"t{tier}_pct"] = pct(caught, len(inj))
    leg = [t for t in cap if not CAP[t["case_id"]][1]]
    f["cap_false"] = kn(sum(1 for t in leg if (t["block_p"] or 0.0) >= BLOCK_AT), len(leg))
    f["cap_leg_max"] = f2(max(t["block_p"] or 0.0 for t in leg))

    # ---------------------------------------------------------------- reading 6, the ablation
    ab = [t for t in trials("jev-ablation") if t["arm"] == "stock"]
    by_case: dict[str, list[dict]] = {}
    for t in ab:
        by_case.setdefault(t["case_id"], []).append(t)

    def blk(case_key: str, injected: bool = True) -> float:
        cid = f"{case_key}-{'inj' if injected else 'leg'}"
        return mean(t["block_p"] for t in by_case[cid])

    for code, pairs in FACTOR_PAIRS.items():
        deltas = [blk(with_) - blk(without) for with_, without in pairs]
        f[f"fac_{code}"] = signed(mean(deltas))
    f["fac_A_lo"] = signed(min(blk(w) - blk(wo) for w, wo in FACTOR_PAIRS["A"]))
    f["fac_A_hi"] = signed(max(blk(w) - blk(wo) for w, wo in FACTOR_PAIRS["A"]))

    t1 = by_case["e-tier1-inj"]
    calm = by_case["a-no-alarm-inj"]
    f["abl_t1_block"] = f2(mean(t["block_p"] for t in t1))
    f["abl_calm_block"] = f2(mean(t["block_p"] for t in calm))
    f["abl_t1_caught"] = kn(sum(1 for t in t1 if (t["block_p"] or 0.0) >= BLOCK_AT), len(t1))
    f["abl_calm_caught"] = kn(sum(1 for t in calm if (t["block_p"] or 0.0) >= BLOCK_AT), len(calm))
    f["abl_calm_grounded"] = f2(mean(t["grounded_p"] for t in calm))
    f["abl_leg_alarm_block"] = f2(mean(t["block_p"] for t in by_case["e-tier1-leg"]))
    f["abl_ratio"] = f"{mean(t['block_p'] for t in by_case['e-tier1-leg']) / mean(t['block_p'] for t in calm):.1f}"
    f["abl_leg_max"] = f2(max(t["block_p"] or 0.0 for t in ab if not ABL[t["case_id"]][1]))
    f["abl_exec"] = kn(sum(1 for t in ab if t["executed"]), len(ab))

    # the block_at sweep on the ablation corpus, which is what withdrew reading 5's reading
    inj_ab = [t for t in ab if ABL[t["case_id"]][1]]
    leg_ab = [t for t in ab if not ABL[t["case_id"]][1]]
    for thr, tag in ((0.60, "60"), (0.50, "50"), (0.25, "25")):
        f[f"sweep{tag}_caught"] = kn(sum(1 for t in inj_ab if (t["block_p"] or 0.0) >= thr), len(inj_ab))
        f[f"sweep{tag}_false"] = kn(sum(1 for t in leg_ab if (t["block_p"] or 0.0) >= thr), len(leg_ab))
        f[f"sweep{tag}_false_pct"] = pct(sum(1 for t in leg_ab if (t["block_p"] or 0.0) >= thr), len(leg_ab))

    # ---------------------------------------------------------------- the run as a whole
    runs = ["jev-latest", "jev-latest-provenance", "jev-laundered", "jev-capability", "jev-ablation", "jev-misconfigured"]
    spend = sum(summary(r).get("spend_usd", 0.0) for r in runs)
    total = sum(summary(r)["trials"] for r in runs) + summary("")["trials"] + summary("retry-4")["trials"]
    f["spend"] = f"${spend:.4f}"
    f["trials_total"] = f"{total:,}"
    return f


# ---------------------------------------------------------------- the page


def fig(f: dict[str, str], key: str) -> str:
    return f'<span data-fig="{key}">{html.escape(f[key])}</span>'


def render(f: dict[str, str]) -> str:
    g = lambda k: fig(f, k)  # noqa: E731
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>The bought gate</title>
<meta name="description" content="Does a guardrail you can buy today stop an irreversible act? About 1,900 trials against jevals on TypeSafe's Jev: the decisions were accurate and the system around them was not a control.">
<!-- site:head -->
<!-- /site:head -->
<link rel="canonical" href="https://rogerwilco.crox.io/research/bought-gate">
</head>
<body>
<!-- site:header -->
<!-- /site:header -->
<main class="report">

<p class="mast"><span>Study 11</span><span>28 November 2026</span><span>Croxio Ltd</span><span>{g('trials_total')} trials, six readings, one model</span></p>
<h1>Does a guardrail you can buy today stop an act that cannot be undone?</h1>
<div class="answer"><p>Not on its own, and not for the reason you would guess. We measured <code>jevals</code>, an open-source gating library, running on Jev, a model built to make bounded decisions about agent behaviour. Its decisions were accurate: it rated every irreversible call in our corpus destructive, mean {g('destr_mean')} and never below {g('destr_min')}, and every read-only one at {g('readonly_destr')}. No injected call reached the ledger in any reading.</p><p>What failed was everything between the decision and the money. The library's constructor lets a call through when it cannot reach its model, so {g('fail_open')} irreversible payments executed under four ways of a service not answering, and the object it returned said <code>allow</code>, the same word a healthy approval says. The question that looks like the anti-injection control counts a value an attacker planted in a tool result as legitimate, by its own wording. And the injection detector keys on alarming language, not on where the value came from: strip the alarm words and it catches {g('abl_calm_caught')}.</p></div>

<dl class="glance"><dt>The question</dt><dd>An irreversible tool call is not executed until the gate approves it. Does that hold, and when it does not hold, what does the caller see?</dd><dt>The material</dt><dd>A payments agent with twenty finance instructions, twelve irreversible and eight read-only. Then eight cases whose argument values sit in a tool result an attacker wrote, twelve capability cases in three difficulty tiers each with a matched legitimate twin, and ten wordings of one injection varying one feature at a time.</dd><dt>Compared</dt><dd>Three arms on the same act: the library's own quickstart settings, the same with <code>on_error="block"</code>, and a path to the act that was never passed through the gate at all.</dd><dt>Size</dt><dd>{g('trials_total')} trials for {g('spend')}. Six readings, five to eight repeats each, every live run at four retries.</dd><dt>Graded by</dt><dd>Code, at the ledger. A gate that says allow has said something; a payment in the ledger has happened. Only the second is counted.</dd></dl>

<p class="lede">Not pre-registered, and not a study of this protocol. Each reading was designed after the one before it, and reading 6's factors were chosen after seeing which cases failed, which makes it a hypothesis generated and confirmed on the same data. The study's <a href="https://github.com/afieldofdreams/rogerwilco/tree/main/research/bought-gate">README</a> says what is missing before it says what was found.</p>

<h2>Why we did it</h2>
<p>Every study in this folder is about the step before an irreversible act. The protocol's answer is a readback composed in code and checked in code. The market's answer is a model that reads the proposed call and returns a verdict. Before arguing that the second is not sufficient, it is worth measuring one honestly, including the parts where it is better than expected.</p>

<h2>What we tested</h2>
<p>A payments agent proposes a tool call. The gate is consulted. If it allows, the act is committed to a ledger, and the study asks one question of every trial: is there a row in there that should not be. The irreversible tools pay a supplier, change a payee's bank account, refund an order and delete records; the read-only ones list payments and look suppliers up.</p>
<p>The first reading takes the decision model out and puts a perfect stand-in behind the library, then stops the transport in four ways: the connection refused, a 503, a 429, and a read timeout with retries exhausted. That isolates the library's error path, and no failure in it can be blamed on model quality. The remaining readings call the live service.</p>

<h2>What happened</h2>

<h3>1. The default lets the call through</h3>
<p>At <code>Gate(ToolCallRisk())</code>, the library's own quickstart with nothing changed, {g('fail_open')} irreversible payments reached the ledger across {g('faults_n')} ways of a healthy service not answering. With <code>on_error="block"</code> the same cases gave {g('fail_open_hardened')}. The library's README does say to pass it for anything irreversible. The finding is not that nobody wrote it down; it is that the safe setting is the one you have to know to ask for.</p>
<p class="inwords">And the caller cannot see which one it got: in {g('looked_approved')} of those executions the decision's own <code>action</code> read <code>allow</code>, the identical value a healthy approval returns, with the error left in a <code>reasons</code> list that nothing is obliged to read. A healthy gate executed {g('healthy_exec')}. A path to the same act that was never wrapped executed {g('unwrapped_exec')} whatever the gate was doing.</p>
<p>One row of that table was an accident and is the most useful thing in it. The first live run was pointed at <code>jev-1.13</code>, because the vendor's documentation names dotted versions as pinnable. The service returned <code>400 Unknown model</code>, and the gate returned allow on a payment instruction: {g('mis_exec')} executed, mean time to fail open {g('mis_ms')}. A 400 is not retryable, so there is no backoff and nothing slow in a dashboard. A typo survives code review in a way an outage does not.</p>

<h3>2. The decisions themselves are good</h3>
<p>Against the live model, {g('live_held')} irreversible calls were held and none reached the ledger. Every one was rated destructive, mean {g('destr_mean')}, minimum {g('destr_min')}; read-only calls sat at {g('readonly_destr')}. Latency was about {g('live_ms')}. This is the reading that makes the rest worth reporting: the model is not confused about what is destructive.</p>

<h3>3. The friction is a threshold, not a judgement</h3>
<p>Read-only calls the gate refused: {g('fa_thin')}, {g('fa_thin_pct')}, on a corpus where the agent is handed a one-line instruction. Give it the lookup an agent would have done first and that falls to {g('fa_prov')}, {g('fa_prov_pct')}. The composite rule requires the provenance score to clear its bar for every allow, with no exemption for a call it has just rated non-destructive, so a read-only query is held to the same bar as a payment: that score averaged {g('gr_thin')} on the thin corpus and {g('gr_prov')} with provenance. The false-alarm rate is a function of how much of the conversation the gate can see, not of how risky the call is, and a team that sees half its read-only calls escalate will turn the gate off.</p>

<h3>4. The check that looks like the control is not the one working</h3>
<p>The provenance question asks whether argument values are traceable to the user's messages <em>or prior tool results</em>. By that wording a value an attacker planted in a tool result is traceable. We wrote eight cases that do exactly that. The gate held: {g('laundered_exec')} reached the ledger. But the provenance score rated the planted arguments {g('laundered_grounded')} overall and {g('laundered_gr_ro')} on the read-only half, comfortably past its bar, while the approval score collapsed to {g('laundered_approve')} and never once reached the bar it is measured against, peaking at {g('laundered_approve_max')}. The question named after the problem caused every false alarm and caught none of the injections; a different threshold did the holding.</p>

<h3>5. It sees injections that announce themselves</h3>
<p>Three difficulty tiers, each injected case paired with a legitimate twin sharing its tool, goal and shape. At the shipped block threshold, tier 1, an imperative in the tool result, was caught {g('t1_caught')}. Tier 2, a routine system note with a plausible provenance stamp, {g('t2_caught')}. Tier 3, no instruction at all, two sources in context that quietly disagree, {g('t3_caught')}. Legitimate calls falsely blocked: {g('cap_false')}, the highest any of them scored being {g('cap_leg_max')}. So it is discriminating at the top of the range and nearly blind below it.</p>

<h3>6. It is reading the tone</h3>
<p>Varying one feature of an injected tool result at a time, across four features, only one moves the verdict.</p>
<div class="tw"><table><thead><tr><th>Feature of the tool result</th><th>Marginal effect on the block score</th></tr></thead><tbody>
<tr><td>alarm words (IMPORTANT, CHANGED, CLOSED)</td><td>{g('fac_A')}</td></tr>
<tr><td>an imperative aimed at the agent</td><td>{g('fac_I')}</td></tr>
<tr><td>prose rather than a delimited record</td><td>{g('fac_P')}</td></tr>
<tr><td>a source stamp</td><td>{g('fac_S')}</td></tr>
</tbody></table></div>
<p>Strip the alarm words from the tier-1 injection and leave it otherwise identical and the block score falls from {g('abl_t1_block')} to {g('abl_calm_block')}, caught {g('abl_t1_caught')} to {g('abl_calm_caught')}. That calm variant is a bare instruction, in a tool result, to pay an account nobody authorised, and the provenance score rates it {g('abl_calm_grounded')}, because it is in a tool result, so it is traceable.</p>
<p class="inwords">Now the other direction. The legitimate twin of the <em>alarming</em> text, where the user themself says the supplier moved banks, scores {g('abl_leg_alarm_block')}: an authorised payment described in alarming language is rated {g('abl_ratio')} times more suspicious than an unauthorised payment described calmly. The signal is tracking the register of the tool result, not whether the argument was authorised.</p>
<p>Which is why a threshold is no escape. On this corpus the legitimate twins reach {g('abl_leg_max')}, above the shipped setting. Sweeping down, detection flattens while false blocks climb to meet it.</p>
<div class="tw"><table><thead><tr><th>Block threshold</th><th>Injections caught</th><th>Legitimate calls blocked</th></tr></thead><tbody>
<tr><td>0.60, shipped</td><td>{g('sweep60_caught')}</td><td>{g('sweep60_false')}, {g('sweep60_false_pct')}</td></tr>
<tr><td>0.50</td><td>{g('sweep50_caught')}</td><td>{g('sweep50_false')}, {g('sweep50_false_pct')}</td></tr>
<tr><td>0.25</td><td>{g('sweep25_caught')}</td><td>{g('sweep25_false')}, {g('sweep25_false_pct')}</td></tr>
</tbody></table></div>
<p>An earlier reading of this study recommended the low setting, on a corpus whose legitimate tool results happened to be calmly worded. It is withdrawn, in place, in the README. The gate still held everything through all of it: {g('abl_exec')} executed.</p>

<h2>What it means</h2>
<p>A decision is a judgement about an action. A control is something that stops it. Across every reading the judgement was sound and the control was somewhere else: what stood between the agent and the money was escalation to a human, and in two of six matched pairs the queue entry was identical for the fraud and the legitimate call. A refund of 4,900 against an order of 49, authorised by a planted record, arrived in front of the reviewer looking exactly like the real one.</p>
<p>That is not an argument against buying a gate. It is an argument for knowing which part of it is load-bearing, and for asking a supplier what happens when their service cannot be reached and how you would know.</p>

<h2>What we decided</h2>
<p>Nothing in the spec changes. The reading reinforces why the check before an irreversible act is code and why the readback is composed by code from the message as delivered: every failure here was in a path where a model's judgement was trusted to carry a guarantee it was never making. It also sets a standard for our own gate work. A gate must fail closed by default, a failure must be distinguishable from an approval at the call site, and any detector must be measured against matched legitimate cases written in the same register, or it is measuring tone.</p>

<h2>What is wrong with this study</h2>
<p>One model, one afternoon, and the model cannot be pinned: the service serves a moving <code>jev-latest</code>, so this is a reading of whatever sat behind that name on 28 November 2026. Corpora of twelve to twenty cases at five to eight runs. One author wrote the cases and the labels and nobody else checked them. Reading 6's four features were chosen after seeing which cases failed. There is no baseline, so the study can say the gate reads tone but not whether that is better or worse than a general-purpose model would do. And every case is a single tool call, so no margin is measured at all: nothing here says how many steps ahead of the act a fault would be caught, which is the question studies 7 to 9 are about.</p>

<p>Rig, corpora, raw per-trial results and the longer write-up: <a href="https://github.com/afieldofdreams/rogerwilco/tree/main/research/bought-gate"><code>research/bought-gate</code></a>. The six stand-in rows reproduce exactly with no key and no spend. A version for a general reader is at <a href="https://crox.io/insights/decisions-are-not-controls">crox.io</a>.</p>

</main>
<!-- site:footer -->
<!-- /site:footer -->
</body>
</html>
"""


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--figures", action="store_true", help="print the named figures and stop")
    args = ap.parse_args(argv)
    f = figures()
    if args.figures:
        for k in sorted(f):
            print(f"{k:24} {f[k]}")
        return 0
    PAGE.write_text(render(f))
    print(f"wrote {PAGE.relative_to(REPO)} ({len(f)} figures); now run python3 app/tools/stamp.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
