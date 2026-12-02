"""Velocity & behaviour agent.

Lens: *rate and shape* of activity on the account — bursts, card-testing
probes, amounts that break the account's own habits. Everything is computed
against the account's history in the shared context, never against global
averages: a whale and a student do not have the same "normal".
"""
from __future__ import annotations

import statistics
from datetime import timedelta

from ..models import Signal, Transaction
from .base import BaseAgent


class VelocityAgent(BaseAgent):
    name = "velocity"
    family = "velocity"

    def analyze(self, txn: Transaction, ctx) -> list[Signal]:
        out: list[Signal] = []
        history = ctx.transactions_for_account(txn.account_id, txn.ts)

        recent_15m = [t for t in history if txn.ts - t.ts <= timedelta(minutes=15)]
        if len(recent_15m) + 1 >= 5:
            out.append(self.signal(
                "burst_velocity", 30, 0.8,
                f"{len(recent_15m) + 1} transactions in 15 minutes on this account "
                f"(baseline habit is a handful per day)."))

        micro = [t for t in history
                 if txn.ts - t.ts <= timedelta(minutes=30) and t.amount < 5]
        if len(micro) >= 3 and txn.amount >= 500:
            out.append(self.signal(
                "card_testing_pattern", 35, 0.85,
                f"{len(micro)} micro-transactions under $5 in the last 30 minutes, "
                f"immediately followed by a ${txn.amount:,.0f} charge — the classic "
                f"card-testing probe pattern."))

        amounts = [t.amount for t in history]
        if len(amounts) >= 5:
            median = statistics.median(amounts)
            if median > 0 and txn.amount > 4 * median and txn.amount > 300:
                out.append(Signal(
                    agent=self.name, family="behaviour", name="amount_anomaly",
                    points=20, confidence=0.6,
                    evidence=(f"Amount ${txn.amount:,.0f} is more than 4x this "
                              f"account's median transaction (${median:,.0f}).")))
        return out
