"""The risk engine — where FraudSOC's opinion lives.

Two ideas, both borrowed from SOC triage:

1. **The conjunctive escalation rule.** A case reaches a human only when
   *independent* signal families corroborate each other. One family
   screaming alone — a burst, a foreign IP, a big amount — is how you
   drown analysts in false positives. Two families agreeing is a story.

2. **False-positive economics.** Every disposition has a price in analyst
   minutes. The engine tracks the price it spends, because a fraud system
   that pages a human 400 times a day has not detected fraud, it has
   *become* the incident.

Dispositions:
- score >= 85 and >= 2 families                       -> BLOCK
- score >= 60 and >= 2 families                       -> ESCALATE
- a confirmed attacker from shared memory is back,
  corroborated by any second family, score >= 40      -> ESCALATE
  (the "remember the attacker" rule)
- score >= 35, or score >= 25 with >= 2 families      -> MONITOR
- otherwise                                           -> AUTO_CLEAR
"""
from __future__ import annotations

from .models import Disposition, Signal, Verdict

ANALYST_MINUTES = {
    Disposition.AUTO_CLEAR: 0,
    Disposition.MONITOR: 5,
    Disposition.ESCALATE: 25,
    Disposition.BLOCK: 30,
}

ESCALATE_SCORE = 60
BLOCK_SCORE = 85
MONITOR_SCORE = 35


class RiskEngine:
    def decide(self, txn_id: str, signals: list[Signal]) -> Verdict:
        score = min(100.0, sum(s.weighted for s in signals))
        families = sorted({s.family for s in signals})
        memory_hit = any(s.name == "memory_hit_confirmed_attacker" for s in signals)

        if score >= BLOCK_SCORE and len(families) >= 2:
            disposition, rule = Disposition.BLOCK, "block_rule"
            rationale = (f"Score {score:.0f} with {len(families)} independent "
                         f"families in agreement — too corroborated to let through.")
        elif score >= ESCALATE_SCORE and len(families) >= 2:
            disposition, rule = Disposition.ESCALATE, "conjunctive_escalation"
            rationale = (f"Score {score:.0f} across {len(families)} independent "
                         f"families ({', '.join(families)}). No single detector "
                         f"paged a human; the corroboration did.")
        elif memory_hit and len(families) >= 2 and score >= 40:
            disposition, rule = Disposition.ESCALATE, "remember_the_attacker"
            rationale = ("A confirmed attacker from shared memory is back, and a "
                         "second family corroborates. Known actors do not get "
                         "the benefit of the doubt.")
        elif score >= MONITOR_SCORE or (score >= 25 and len(families) >= 2):
            disposition, rule = Disposition.MONITOR, "watch_rule"
            rationale = (f"Score {score:.0f} — real signal, not enough independent "
                         f"corroboration to spend an analyst. Watched cheaply.")
        else:
            disposition, rule = Disposition.AUTO_CLEAR, "clear_rule"
            rationale = (f"Score {score:.0f}. Whatever fired here fires on honest "
                         f"customers every day; clearing it is the correct call.")

        return Verdict(txn_id=txn_id, score=round(score, 1), disposition=disposition,
                       signals=signals, families=families, rule_fired=rule,
                       rationale=rationale)
