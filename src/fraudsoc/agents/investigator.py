"""Investigator agent — writes the case file.

When the engine escalates, a human analyst gets paged. This agent's job is
to make sure the page is worth it: a case summary written the way a senior
SOC analyst writes a handoff note — what happened, what corroborates it,
what it connects to, what to do next, and what would change the verdict.

The narrative engine is deterministic by default (built from the structured
signals, so the demo runs offline and the text is always faithful to the
evidence). ``narrate_with_llm`` is the plug point: give it any callable
that takes the structured case brief and returns prose, and it replaces
the template without touching the pipeline.
"""
from __future__ import annotations

from typing import Callable, Optional

from ..models import CaseFile, Transaction, Verdict


class InvestigatorAgent:
    name = "investigator"

    def __init__(self, llm_narrator: Optional[Callable[[dict], str]] = None):
        self.llm_narrator = llm_narrator

    def build_case(self, case_id: str, txn: Transaction, verdict: Verdict,
                   linked_cases: list[str], ctx) -> CaseFile:
        playbook_hits = ctx.search_knowledge(
            " ".join(verdict.families) + " fraud playbook").hits
        brief = {
            "case_id": case_id,
            "txn": txn,
            "verdict": verdict,
            "linked_cases": linked_cases,
            "history_count": len(ctx.transactions_for_account(txn.account_id, txn.ts)),
            "playbooks": [h.value.get("title", h.key) for h in playbook_hits[:2]],
        }
        narrative = (self.llm_narrator(brief) if self.llm_narrator
                     else self._template_narrative(brief))
        case = CaseFile(
            case_id=case_id, txn_id=txn.txn_id,
            opened_at=txn.ts.isoformat(), disposition=verdict.disposition,
            score=verdict.score, narrative=narrative,
            signals=verdict.signals, linked_cases=linked_cases)
        return case

    def _template_narrative(self, brief: dict) -> str:
        txn: Transaction = brief["txn"]
        verdict: Verdict = brief["verdict"]
        by_family: dict[str, list] = {}
        for s in verdict.signals:
            by_family.setdefault(s.family, []).append(s)

        lines = [
            f"CASE {brief['case_id']} — {verdict.disposition.value} "
            f"(risk {verdict.score:.0f}/100)",
            f"Transaction {txn.txn_id}: ${txn.amount:,.2f} {txn.currency} at "
            f"{txn.merchant} ({txn.merchant_category}) on account "
            f"{txn.account_id}, {txn.ts:%Y-%m-%d %H:%M}.",
            "",
            "Why this reached a human — independent signal families:",
        ]
        for family, sigs in sorted(by_family.items()):
            for s in sigs:
                lines.append(f"  [{family}] {s.evidence}")
        lines.append("")
        lines.append(f"Rule fired: {verdict.rule_fired}. {verdict.rationale}")
        if brief.get("playbooks"):
            lines.append(f"Playbook references: {'; '.join(brief['playbooks'])}.")
        if brief["linked_cases"]:
            lines.append(f"Connected cases: {', '.join(brief['linked_cases'])}. "
                         f"The dots are shared infrastructure, not similar amounts.")
        lines += [
            "",
            "Recommended analyst actions:",
            "  1. Hold further transactions on the involved card pending review.",
            "  2. Step up authentication and contact the holder on the number "
            "already on file — never on a number supplied by the caller.",
            "  3. If confirmed, promote every entity on this case to shared "
            "memory so the next attempt is caught at the door.",
            "",
            "What would change this verdict: a verified travel notice or a "
            "holder-confirmed device change covering the same window would "
            "downgrade the device/IP family and drop this below escalation.",
        ]
        return "\n".join(lines)
