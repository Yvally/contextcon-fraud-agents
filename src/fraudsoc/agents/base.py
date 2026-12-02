"""Base class for the specialist signal agents.

A signal agent never decides. It observes one transaction through one lens,
reads what it needs from the shared context, and emits Signals with plain
language evidence. Deciding is the risk engine's job; explaining is the
investigator's. That separation is deliberate: it is how a SOC keeps any
single detector from paging a human on its own.
"""
from __future__ import annotations

from ..models import Signal, Transaction


class BaseAgent:
    name = "base"
    family = "base"

    def analyze(self, txn: Transaction, ctx) -> list[Signal]:
        raise NotImplementedError

    def signal(self, name: str, points: float, confidence: float, evidence: str) -> Signal:
        return Signal(agent=self.name, family=self.family, name=name,
                      points=points, confidence=confidence, evidence=evidence)
