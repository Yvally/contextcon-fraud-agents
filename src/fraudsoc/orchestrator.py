"""The orchestrator — a SOC shift, in code.

Pipeline per transaction:
1. The transaction lands in the shared context (the datapack).
2. The MemoryAgent checks shared memory first — known attackers are
   cheapest to catch at the door.
3. The specialist agents run (velocity, device/IP, link analysis). Each
   posts its findings to the case conversation, so the *next* agent — and
   any human — works from shared context, not from a silo.
4. The risk engine applies the conjunctive rule and prices the decision
   in analyst minutes.
5. On ESCALATE/BLOCK the investigator writes the case file (an artifact)
   and the full decision trace is stored. Nothing reaches a human without
   a trace that explains it.
"""
from __future__ import annotations

import itertools

from .agents import (DeviceIPAgent, InvestigatorAgent, LinkAnalysisAgent,
                     MemoryAgent, VelocityAgent)
from .context_layer import estimate_tokens
from .feedback import AnalystFeedback
from .models import DecisionTrace, Disposition, Transaction, Verdict
from .scoring import ANALYST_MINUTES, RiskEngine


class Orchestrator:
    def __init__(self, ctx):
        self.ctx = ctx
        self.memory_agent = MemoryAgent()
        self.signal_agents = [VelocityAgent(), DeviceIPAgent(), LinkAnalysisAgent()]
        self.engine = RiskEngine()
        self.investigator = InvestigatorAgent()
        self.feedback = AnalystFeedback(ctx)
        self._case_seq = itertools.count(1)
        self.stats = {
            "processed": 0,
            "analyst_minutes": 0,
            "tokens_sent": 0,
            "tokens_naive": 0,
            "by_disposition": {d.value: 0 for d in Disposition},
        }

    def _naive_context_tokens(self) -> int:
        result = self.ctx.search_memory("", scopes=("shared", "private"))
        knowledge = self.ctx.search_knowledge("")
        return result.tokens_naive + knowledge.tokens_naive

    def process(self, txn: Transaction) -> Verdict:
        self.ctx.record_transaction(txn)
        case_id = f"CASE-{next(self._case_seq):04d}"

        agent_steps = []
        signals = []
        tokens_sent = 0

        ordered = [self.memory_agent, *self.signal_agents]
        for agent in ordered:
            found = agent.analyze(txn, self.ctx)
            signals.extend(found)
            step = {"agent": agent.name, "signals": [s.name for s in found]}
            agent_steps.append(step)
            search = getattr(agent, "last_search", None)
            if search is not None:
                tokens_sent += search.tokens_sent
            for s in found:
                self.ctx.add_conversation_message(
                    case_id, agent.name, f"[{s.family}] {s.name}: {s.evidence}")

        verdict = self.engine.decide(txn.txn_id, signals)
        naive = self._naive_context_tokens()
        tokens_sent = max(tokens_sent, estimate_tokens(" ".join(
            s.evidence for s in signals)) if signals else 12)

        linked_cases: list[str] = []
        if verdict.disposition in (Disposition.ESCALATE, Disposition.BLOCK):
            for kind, value in txn.entities().items():
                linked_cases.extend(
                    c for c in self.ctx.cases_for_entity(kind, value)
                    if c != case_id)
            linked_cases = sorted(set(linked_cases))
            case = self.investigator.build_case(case_id, txn, verdict,
                                                linked_cases, self.ctx)
            self.ctx.put_case(case)
            self.ctx.put_artifact(case_id, "case_file", case.to_dict())
            self.ctx.add_conversation_message(
                case_id, "investigator",
                f"Case opened ({verdict.disposition.value}, risk "
                f"{verdict.score:.0f}). Narrative written to the case file.")

        trace = DecisionTrace(
            case_id=case_id, txn_id=txn.txn_id, ts=txn.ts.isoformat(),
            agent_steps=agent_steps, verdict=verdict.to_dict(),
            context_tokens_sent=tokens_sent, context_tokens_naive=naive)
        self.ctx.add_trace(trace)

        self.stats["processed"] += 1
        self.stats["analyst_minutes"] += ANALYST_MINUTES[verdict.disposition]
        self.stats["tokens_sent"] += tokens_sent
        self.stats["tokens_naive"] += naive
        self.stats["by_disposition"][verdict.disposition.value] += 1
        verdict.case_id = case_id  # convenience for callers/tests
        return verdict
