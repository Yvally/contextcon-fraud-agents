"""Link analysis agent — "connect the dots".

Lens: the entity graph. Accounts, cards, devices and IPs are nodes; a
transaction is an edge. Fraud rings reuse infrastructure, so a brand-new
account that shares a device *and* an IP with two other accounts is not
three coincidences. This agent also checks whether any entity on the
transaction already sits inside a confirmed fraud case.
"""
from __future__ import annotations

import json

from ..models import Signal, Transaction
from .base import BaseAgent


class LinkAnalysisAgent(BaseAgent):
    name = "link_analysis"
    family = "link"

    def analyze(self, txn: Transaction, ctx) -> list[Signal]:
        out: list[Signal] = []
        entities = txn.entities()

        shared_kinds: dict[str, set[str]] = {}
        for kind, value in entities.items():
            if kind == "account":
                continue
            others = {a for a in ctx.accounts_for_entity(kind, value)
                      if a != txn.account_id}
            if others:
                shared_kinds[kind] = others

        all_others = set().union(*shared_kinds.values()) if shared_kinds else set()
        if len(shared_kinds) == 1 and all_others:
            kind = next(iter(shared_kinds))
            out.append(self.signal(
                "shared_infrastructure", 20, 0.7,
                f"This account shares its {kind} with "
                f"{len(all_others)} other account(s): "
                f"{', '.join(sorted(all_others))}."))
        if len(shared_kinds) >= 2:
            out.append(self.signal(
                "ring_density", 30, 0.8,
                f"Account shares {', '.join(sorted(shared_kinds))} with "
                f"{len(all_others)} other account(s) — infrastructure reuse "
                f"across entity types is a ring pattern, not a coincidence."))

        confirmed = []
        for kind, value in entities.items():
            if kind == "account":
                # The account on a confirmed case is the *victim* of that
                # case, not the attacker. Linking a victim to its own
                # victimhood would punish the customer for being robbed.
                continue
            for case_id in ctx.cases_for_entity(kind, value):
                case = ctx.get_case(case_id)
                if case and case.get("status") == "CONFIRMED_FRAUD" \
                        and case.get("txn_id") != txn.txn_id:
                    confirmed.append(case_id)
        if confirmed:
            out.append(self.signal(
                "linked_to_confirmed_fraud", 35, 0.9,
                f"An entity on this transaction already appears in confirmed "
                f"fraud case(s): {', '.join(sorted(set(confirmed)))}."))
        return out
