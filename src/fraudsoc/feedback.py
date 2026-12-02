"""Analyst feedback — the learning loop.

This is where the system stops being a detector and starts being a team.
When an analyst closes a case, their verdict is written back into the
context: the case's entities are saved as memories, and a *confirmed*
verdict promotes them to shared memory, where the MemoryAgent will catch
the same device, IP or card on sight — on any account, in any future case.

A false-positive verdict teaches too: the entities are stored as cleared,
so the team can measure which detectors cried wolf.
"""
from __future__ import annotations


class AnalystFeedback:
    def __init__(self, ctx):
        self.ctx = ctx

    def close_case(self, case_id: str, confirmed_fraud: bool, analyst: str = "analyst") -> dict:
        case = self.ctx.get_case(case_id)
        if case is None:
            raise KeyError(f"unknown case {case_id}")
        txn_id = case["txn_id"]
        txn = next((t for t in self.ctx.all_transactions() if t.txn_id == txn_id), None)
        if txn is None:
            raise KeyError(f"case {case_id} references unknown transaction {txn_id}")

        case["status"] = "CONFIRMED_FRAUD" if confirmed_fraud else "CONFIRMED_LEGIT"
        from .models import CaseFile, Disposition
        updated = CaseFile(
            case_id=case["case_id"], txn_id=txn_id, opened_at=case["opened_at"],
            disposition=Disposition(case["disposition"]), score=case["score"],
            narrative=case["narrative"], linked_cases=case.get("linked_cases", []),
            status=case["status"])
        self.ctx.put_case(updated)

        # Promotion policy — the SOC nuance that keeps the cure from
        # hurting the victim: attacker *infrastructure* (device, IP) is
        # always promoted. The card is promoted only when the card itself
        # is the compromised instrument — a card-testing case, or one card
        # shared across accounts. In an account takeover the card belongs
        # to the victim; promoting it would flag the customer's own next
        # purchase, which is exactly the false positive this system
        # exists to avoid.
        signal_names = {s.get("name") for s in case.get("signals", [])}
        card_is_weapon = ("card_testing_pattern" in signal_names
                          or len(self.ctx.accounts_for_entity("card", txn.card_id)) > 1)

        promoted = []
        for kind, value in txn.entities().items():
            if kind == "account":
                continue
            if kind == "card" and not (confirmed_fraud and card_is_weapon):
                if not confirmed_fraud:
                    pass  # still recorded below as cleared
                else:
                    continue  # victim's card: neither promoted nor flagged
            key = f"entity:{kind}:{value}"
            self.ctx.put_memory("private", key, {
                "entity_kind": kind,
                "entity_value": value,
                "verdict": "confirmed_fraud" if confirmed_fraud else "cleared",
                "case_id": case_id,
                "closed_by": analyst,
            }, tags=["entity", kind, "confirmed_fraud" if confirmed_fraud else "cleared"])
            if confirmed_fraud:
                self.ctx.promote_memory(key)
                promoted.append(key)

        self.ctx.add_conversation_message(
            case_id, analyst,
            f"Case closed as {case['status']} by {analyst}. "
            + (f"Promoted to shared memory: {', '.join(promoted)}."
               if promoted else "No entities promoted."))
        return {"case_id": case_id, "status": case["status"], "promoted": promoted}
