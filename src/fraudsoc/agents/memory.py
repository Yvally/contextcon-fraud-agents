"""Memory agent — "remember the attacker".

Lens: the team's shared memory. When an analyst confirms a fraud case, the
feedback loop promotes the case's entities (device, IP, card) into shared
memory. This agent checks every incoming transaction against that memory
*before* anything else runs, because a known attacker returning is the
highest-value signal in the building — and it costs almost no context:
relevance-scored retrieval sends a handful of tokens, not the datapack.
"""
from __future__ import annotations

from ..models import Signal, Transaction
from .base import BaseAgent


class MemoryAgent(BaseAgent):
    name = "memory"
    family = "memory"

    def analyze(self, txn: Transaction, ctx) -> list[Signal]:
        out: list[Signal] = []
        self.last_search = None
        for kind, value in txn.entities().items():
            if kind == "account":
                continue
            result = ctx.search_memory(f"{kind} {value} confirmed_fraud",
                                       scopes=("shared",))
            self.last_search = result
            for hit in result.hits:
                if hit.value.get("entity_value") == value \
                        and hit.value.get("verdict") == "confirmed_fraud":
                    out.append(self.signal(
                        "memory_hit_confirmed_attacker", 40, 0.95,
                        f"{kind} {value} is in shared memory: it was confirmed "
                        f"as fraud in case {hit.value.get('case_id')} and an "
                        f"analyst promoted it so every agent would remember. "
                        f"Now it is back."))
        return out
