import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fraudsoc.models import Disposition, Signal          # noqa: E402
from fraudsoc.scoring import RiskEngine                   # noqa: E402


def sig(family, name, points, conf=1.0):
    return Signal(agent="test", family=family, name=name,
                  points=points, confidence=conf, evidence="evidence")


class TestConjunctiveRule(unittest.TestCase):
    def setUp(self):
        self.engine = RiskEngine()

    def test_single_loud_family_never_escalates(self):
        # One family at maximum volume: a burst alone is honest life.
        v = self.engine.decide("T1", [sig("velocity", "burst_velocity", 95)])
        self.assertNotIn(v.disposition, (Disposition.ESCALATE, Disposition.BLOCK))

    def test_two_families_escalate(self):
        v = self.engine.decide("T2", [sig("velocity", "burst_velocity", 35),
                                      sig("device_ip", "geo_mismatch", 35)])
        self.assertEqual(v.disposition, Disposition.ESCALATE)
        self.assertEqual(v.rule_fired, "conjunctive_escalation")

    def test_very_high_two_families_block(self):
        v = self.engine.decide("T3", [sig("velocity", "card_testing_pattern", 50),
                                      sig("link", "ring_density", 45)])
        self.assertEqual(v.disposition, Disposition.BLOCK)

    def test_remember_the_attacker_rule(self):
        v = self.engine.decide("T4", [
            sig("memory", "memory_hit_confirmed_attacker", 40, 0.95),
            sig("device_ip", "new_device", 15, 0.7)])
        self.assertEqual(v.disposition, Disposition.ESCALATE)
        self.assertEqual(v.rule_fired, "remember_the_attacker")

    def test_quiet_transaction_clears(self):
        v = self.engine.decide("T5", [sig("device_ip", "geo_mismatch", 20, 0.75)])
        self.assertEqual(v.disposition, Disposition.AUTO_CLEAR)


if __name__ == "__main__":
    unittest.main()
