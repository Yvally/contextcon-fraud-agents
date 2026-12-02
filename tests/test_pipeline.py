import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fraudsoc import LocalContextStore, Orchestrator      # noqa: E402
from fraudsoc.data import build_dataset, seed_knowledge   # noqa: E402
from fraudsoc.models import Disposition                   # noqa: E402


class TestEndToEnd(unittest.TestCase):
    """The demo scenario, asserted. If any of these fail, the story we tell
    the judges is false, so the build is red."""

    @classmethod
    def setUpClass(cls):
        cls.ctx = LocalContextStore()
        seed_knowledge(cls.ctx)
        cls.orch = Orchestrator(cls.ctx)
        cls.phase1, cls.phase2, cls.truth = build_dataset()
        cls.verdicts = {}
        cls.escalated_cases = []
        for txn in cls.phase1:
            v = cls.orch.process(txn)
            cls.verdicts[txn.txn_id] = v
            if v.disposition in (Disposition.ESCALATE, Disposition.BLOCK):
                cls.escalated_cases.append(v.case_id)
        for case_id in cls.escalated_cases:
            cls.orch.feedback.close_case(case_id, confirmed_fraud=True)
        for txn in cls.phase2:
            cls.verdicts[txn.txn_id] = cls.orch.process(txn)

    def test_ato_ring_escalates(self):
        ring = [t for t in self.phase1
                if t.device_id == "DEV-X9" and self.truth[t.txn_id] == "fraud"]
        self.assertEqual(len(ring), 3)
        for txn in ring:
            self.assertIn(self.verdicts[txn.txn_id].disposition,
                          (Disposition.ESCALATE, Disposition.BLOCK),
                          f"ATO transaction {txn.txn_id} did not escalate")

    def test_card_testing_money_shot_caught(self):
        shots = [t for t in self.phase1
                 if t.account_id == "ACC-104" and t.amount >= 500]
        self.assertEqual(len(shots), 1)
        self.assertIn(self.verdicts[shots[0].txn_id].disposition,
                      (Disposition.ESCALATE, Disposition.BLOCK))

    def test_traveller_not_escalated(self):
        travel = [t for t in self.phase1 if t.account_id == "ACC-105"
                  and t.ip_country == "FR"]
        self.assertTrue(travel)
        for txn in travel:
            self.assertNotIn(self.verdicts[txn.txn_id].disposition,
                             (Disposition.ESCALATE, Disposition.BLOCK),
                             "the traveller was paged — false-positive economics broken")

    def test_salary_spike_not_escalated(self):
        spike = [t for t in self.phase1 if t.account_id == "ACC-106"
                 and t.channel == "pos"]
        self.assertTrue(spike)
        for txn in spike:
            self.assertNotIn(self.verdicts[txn.txn_id].disposition,
                             (Disposition.ESCALATE, Disposition.BLOCK))

    def test_repeat_attacker_caught_by_memory(self):
        repeat = [t for t in self.phase2 if t.device_id == "DEV-R7"]
        self.assertEqual(len(repeat), 1)
        v = self.verdicts[repeat[0].txn_id]
        self.assertIn(v.disposition, (Disposition.ESCALATE, Disposition.BLOCK))
        names = [s.name for s in v.signals]
        self.assertIn("memory_hit_confirmed_attacker", names,
                      "the catch must come from shared memory, not luck")

    def test_no_legit_escalations_anywhere(self):
        for txn in self.phase1 + self.phase2:
            if self.truth[txn.txn_id] == "legit":
                self.assertNotIn(
                    self.verdicts[txn.txn_id].disposition,
                    (Disposition.ESCALATE, Disposition.BLOCK),
                    f"legit transaction {txn.txn_id} escalated")

    def test_every_escalation_has_a_trace_and_case_file(self):
        for txn in self.phase1 + self.phase2:
            v = self.verdicts[txn.txn_id]
            if v.disposition in (Disposition.ESCALATE, Disposition.BLOCK):
                traces = self.ctx.get_traces(v.case_id)
                self.assertEqual(len(traces), 1)
                self.assertIsNotNone(self.ctx.get_artifact(v.case_id, "case_file"))


if __name__ == "__main__":
    unittest.main()
