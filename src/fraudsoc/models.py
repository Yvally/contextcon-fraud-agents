"""Core data model for FraudSOC.

Everything an agent emits is a Signal. Everything the engine decides is a
Verdict. Everything an analyst would open is a CaseFile. Every decision is
kept as a DecisionTrace so any verdict can be replayed and explained.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Any


@dataclass
class Transaction:
    txn_id: str
    ts: datetime
    account_id: str
    amount: float
    currency: str
    merchant: str
    merchant_category: str
    card_id: str
    device_id: str
    ip: str
    ip_country: str
    account_country: str
    channel: str = "web"  # web | mobile | pos

    def entities(self) -> dict[str, str]:
        """Entity identifiers other agents and the memory can link on."""
        return {
            "account": self.account_id,
            "card": self.card_id,
            "device": self.device_id,
            "ip": self.ip,
        }


@dataclass
class Signal:
    """One weak (or strong) indicator from one specialist agent.

    `family` is the independence class used by the conjunctive escalation
    rule: two signals from the same family never escalate a case on their
    own, no matter how loud they are.
    """

    agent: str
    family: str  # velocity | device_ip | link | memory | behaviour
    name: str
    points: float  # contribution to the 0..100 risk score, before confidence
    confidence: float  # 0..1
    evidence: str  # human-readable, goes into the case file verbatim

    @property
    def weighted(self) -> float:
        return self.points * self.confidence

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Disposition(str, Enum):
    AUTO_CLEAR = "AUTO_CLEAR"    # no analyst time spent
    MONITOR = "MONITOR"          # cheap watch, 5 analyst-minutes if reviewed
    ESCALATE = "ESCALATE"        # full case opened for an analyst
    BLOCK = "BLOCK"              # transaction blocked + case opened


@dataclass
class Verdict:
    txn_id: str
    score: float
    disposition: Disposition
    signals: list[Signal]
    families: list[str]
    rule_fired: str
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["disposition"] = self.disposition.value
        return d


@dataclass
class DecisionTrace:
    """The audit record of one decision. Stored in the context layer so a
    judge, an auditor or another agent can replay *why* in under a minute."""

    case_id: str
    txn_id: str
    ts: str
    agent_steps: list[dict[str, Any]]
    verdict: dict[str, Any]
    context_tokens_sent: int
    context_tokens_naive: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CaseFile:
    case_id: str
    txn_id: str
    opened_at: str
    disposition: Disposition
    score: float
    narrative: str = ""
    signals: list[Signal] = field(default_factory=list)
    linked_cases: list[str] = field(default_factory=list)
    status: str = "OPEN"  # OPEN | CONFIRMED_FRAUD | CONFIRMED_LEGIT

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["disposition"] = self.disposition.value
        return d
