#!/usr/bin/env python3
"""FraudSOC — one-command demo.

    python3 run_demo.py

Runs the full SOC shift over the synthetic dataset: phase 1 traffic, the
analyst feedback loop that promotes confirmed attackers into shared
memory, then phase 2 — where the same device comes back and is caught at
the door. Prints the triage board, the false-positive economics, the
context (token) metrics, and one full case file with its decision trace.

Uses the real Meko context engine when MEKO_API_KEY is set; otherwise the
local Meko-shaped store, so the demo runs anywhere, offline.

Presenter mode (for recording):

    python3 run_demo.py --present

Runs the exact same demo, but replays the output one section at a time:
each section appears only when the presenter presses Enter, separated by
a screen of blank lines so nothing ahead is ever visible. Print order in
this mode only: the case file (THE CATCH) is shown before the SCOREBOARD,
so the story reads in narrative order. The plain run is unchanged.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from fraudsoc import open_context           # noqa: E402
from fraudsoc.data import build_dataset, seed_knowledge  # noqa: E402
from fraudsoc.models import Disposition     # noqa: E402
from fraudsoc.orchestrator import Orchestrator  # noqa: E402

LINE = "=" * 74


def board(orch: Orchestrator, title: str) -> None:
    s = orch.stats
    print(f"\n{title}")
    for name, count in s["by_disposition"].items():
        print(f"  {name:<11} {count}")


def _chunks(text: str) -> list[str]:
    """Split a full demo output into its six sections, in the order the
    presenter narrates them: intro + phase 1, analyst feedback, phase 2,
    THE CATCH, SCOREBOARD, closing line."""
    markers = ["\nANALYST FEEDBACK —",
               "\nPHASE 2 —",
               f"\n{LINE}\nSCOREBOARD",
               f"\n{LINE}\nTHE CATCH",
               f"\n{LINE}\nDemo complete"]
    cuts = []
    pos = 0
    for marker in markers:
        idx = text.index(marker, pos)
        cuts.append(idx)
        pos = idx + 1
    bounds = [0] + cuts + [len(text)]
    raw = [text[bounds[i]:bounds[i + 1]] for i in range(len(bounds) - 1)]
    # raw print order is intro, analyst, phase 2, scoreboard, catch,
    # closing; the presenter order swaps the catch before the scoreboard.
    return [raw[0], raw[1], raw[2], raw[4], raw[3], raw[5]]


def _present(text: str) -> None:
    for i, chunk in enumerate(_chunks(text)):
        if i:
            input()  # presenter presses Enter; nothing is echoed on screen
            print("\n" * 60, end="")
        print(chunk, end="", flush=True)


def main() -> int:
    if "--present" in sys.argv:
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _demo()
        _present(buf.getvalue())
        return rc
    return _demo()


def _demo() -> int:
    ctx = open_context()
    backend = type(ctx).__name__
    seed_knowledge(ctx)
    orch = Orchestrator(ctx)
    phase1, phase2, truth = build_dataset()
    amounts = {}

    print(LINE)
    print("FraudSOC — a fraud queue run like a SOC")
    print(f"Context backend: {backend} "
          f"({'real Meko via MCP' if backend == 'MekoContextStore' else 'local Meko-shaped store'})")
    print(LINE)

    # ---------------- phase 1 -------------------------------------------
    print(f"\nPHASE 1 — {len(phase1)} transactions stream in "
          f"(Dec 28-30, 2026). Only corroborated stories page a human.\n")
    escalated_cases: dict[str, str] = {}  # case_id -> txn_id
    for txn in phase1:
        amounts[txn.txn_id] = txn.amount
        verdict = orch.process(txn)
        if verdict.disposition in (Disposition.ESCALATE, Disposition.BLOCK):
            escalated_cases[verdict.case_id] = txn.txn_id
            print(f"  {verdict.disposition.value:<9} {txn.txn_id}  "
                  f"${txn.amount:>8,.2f}  {txn.account_id}  "
                  f"risk {verdict.score:>5.1f}  [{verdict.rule_fired}]")
    board(orch, "Triage board after phase 1:")

    # ---------------- analyst feedback ----------------------------------
    print(f"\nANALYST FEEDBACK — the shift lead reviews the "
          f"{len(escalated_cases)} escalated cases. All are confirmed fraud;")
    print("their devices, IPs and cards are promoted to SHARED MEMORY.")
    for case_id in escalated_cases:
        result = orch.feedback.close_case(case_id, confirmed_fraud=True,
                                          analyst="shift-lead")
        print(f"  {case_id}: {result['status']} -> promoted "
              f"{len(result['promoted'])} entities")

    # ---------------- phase 2 -------------------------------------------
    print(f"\nPHASE 2 — {len(phase2)} transactions (Jan 2, 2027). "
          f"Watch ACC-108.\n")
    repeat_case = None
    for txn in phase2:
        amounts[txn.txn_id] = txn.amount
        verdict = orch.process(txn)
        if verdict.disposition in (Disposition.ESCALATE, Disposition.BLOCK):
            print(f"  {verdict.disposition.value:<9} {txn.txn_id}  "
                  f"${txn.amount:>8,.2f}  {txn.account_id}  "
                  f"risk {verdict.score:>5.1f}  [{verdict.rule_fired}]")
            if txn.account_id == "ACC-108":
                repeat_case = verdict.case_id
    board(orch, "Triage board, full run:")

    # ---------------- scoreboard ----------------------------------------
    # A transaction counts as escalated if its stored decision trace says
    # ESCALATE or BLOCK. The scoreboard reads the traces back out of the
    # context layer — the same records an auditor would replay.
    fraud_value_total = sum(amounts[t] for t, lbl in truth.items() if lbl == "fraud")
    fraud_value_caught = 0.0
    legit_escalations = 0
    fraud_escalations = 0
    case_ids = [f"CASE-{i:04d}" for i in range(1, orch.stats["processed"] + 1)]
    traced = {}
    for cid in case_ids:
        for tr in ctx.get_traces(cid):
            traced[tr["txn_id"]] = tr["verdict"]["disposition"]
    for txn_id, disp in traced.items():
        if disp in ("ESCALATE", "BLOCK"):
            if truth.get(txn_id) == "fraud":
                fraud_escalations += 1
                fraud_value_caught += amounts.get(txn_id, 0.0)
            else:
                legit_escalations += 1
    total_escalations = fraud_escalations + legit_escalations
    precision = (fraud_escalations / total_escalations) if total_escalations else 0.0

    s = orch.stats
    naive_minutes = s["processed"] * 25
    print(f"\n{LINE}\nSCOREBOARD (ground truth is synthetic and known)\n{LINE}")
    print(f"  Transactions processed        : {s['processed']}")
    print(f"  Escalations/blocked           : {total_escalations} "
          f"({fraud_escalations} fraud, {legit_escalations} false positives)")
    print(f"  Precision on escalations      : {precision:.0%}")
    print(f"  Fraud value attempted         : ${fraud_value_total:,.2f}")
    print(f"  Fraud value escalated/blocked : ${fraud_value_caught:,.2f} "
          f"({(fraud_value_caught / fraud_value_total if fraud_value_total else 0):.1%})")
    print(f"  Analyst minutes spent         : {s['analyst_minutes']} "
          f"(review-everything baseline: {naive_minutes}) "
          f"-> {(1 - s['analyst_minutes'] / naive_minutes):.0%} of analyst time saved")
    print(f"  Context tokens sent (retrieval-scored): {s['tokens_sent']:,}")
    print(f"  Context tokens naive (full datapack)  : {s['tokens_naive']:,}")
    if s["tokens_naive"]:
        print(f"  Context saved by relevance scoring    : "
              f"{(1 - s['tokens_sent'] / s['tokens_naive']):.0%}")

    # ---------------- the case file --------------------------------------
    if repeat_case:
        case = ctx.get_artifact(repeat_case, "case_file")
        print(f"\n{LINE}\nTHE CATCH — full case file for the returning attacker\n{LINE}")
        print(case["narrative"])
        trace = ctx.get_traces(repeat_case)[0]
        print("\nDecision trace (audit replay):")
        for step in trace["agent_steps"]:
            print(f"  {step['agent']:<14} -> {', '.join(step['signals']) or 'no signal'}")
        print(f"  verdict        -> {trace['verdict']['disposition']} "
              f"(rule: {trace['verdict']['rule_fired']}, "
              f"score: {trace['verdict']['score']})")
        print(f"  context tokens -> {trace['context_tokens_sent']} sent of "
              f"{trace['context_tokens_naive']} in the datapack")

    print(f"\n{LINE}\nDemo complete. Every verdict above has a stored decision "
          f"trace;\nevery confirmed attacker is now in shared memory.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
