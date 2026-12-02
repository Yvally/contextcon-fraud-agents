import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fraudsoc.context_layer import LocalContextStore     # noqa: E402


class TestSharedMemory(unittest.TestCase):
    def setUp(self):
        self.ctx = LocalContextStore()

    def test_promotion_makes_memory_shared(self):
        self.ctx.put_memory("private", "entity:device:DEV-1",
                            {"entity_kind": "device", "entity_value": "DEV-1",
                             "verdict": "confirmed_fraud", "case_id": "CASE-1"},
                            ["entity", "device", "confirmed_fraud"])
        before = self.ctx.search_memory("device DEV-1 confirmed_fraud",
                                        scopes=("shared",))
        self.assertEqual(before.hits, [])
        self.assertTrue(self.ctx.promote_memory("entity:device:DEV-1"))
        after = self.ctx.search_memory("device DEV-1 confirmed_fraud",
                                       scopes=("shared",))
        self.assertEqual(len(after.hits), 1)
        self.assertEqual(after.hits[0].value["entity_value"], "DEV-1")

    def test_relevance_search_sends_less_than_naive(self):
        for i in range(20):
            self.ctx.put_knowledge(f"doc-{i}", f"Doc {i}",
                                   "unrelated filler text about gardening " * 10,
                                   ["misc"])
        self.ctx.put_knowledge("pb", "Fraud playbook",
                               "card testing velocity micro transactions", ["fraud"])
        result = self.ctx.search_knowledge("card testing velocity")
        self.assertGreaterEqual(len(result.hits), 1)
        self.assertEqual(result.hits[0].key, "pb")
        self.assertLess(result.tokens_sent, result.tokens_naive)

    def test_artifact_versioning(self):
        self.ctx.put_artifact("CASE-1", "case_file", {"narrative": "v1"})
        self.ctx.put_artifact("CASE-1", "case_file", {"narrative": "v2"})
        self.assertEqual(self.ctx.get_artifact("CASE-1", "case_file")["narrative"], "v2")


if __name__ == "__main__":
    unittest.main()
