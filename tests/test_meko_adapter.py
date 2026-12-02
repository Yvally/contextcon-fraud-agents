"""MekoContextStore against the *real* Meko MCP surface, with a fake
transport: the adapter's ``_rpc`` seam is replaced by a stateful fake
server, so no network call ever happens. The fake reproduces the
behaviours verified live on Dec 2, 2026 (see BUILD-LOG.md):

- datapack_list without a conversation_id answers an error payload
  inside a successful result;
- memory_add takes {text, conversation_id} and starts private in mem0;
- memory_promote moves memories by id into the knowledge base and
  evicts them from mem0, so memory_search stops returning them;
- conversation_add_message takes an {input, output} interaction pair.
"""
import json
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fraudsoc.agents.memory import MemoryAgent          # noqa: E402
from fraudsoc.context_layer import MekoContextStore     # noqa: E402
from fraudsoc.models import DecisionTrace, Transaction  # noqa: E402


def _terms(text):
    return set("".join(c if c.isalnum() or c == "_" else " "
                       for c in text.lower()).split())


class FakeMekoServer:
    """A minimal stateful stand-in for mcp.mekodata.ai."""

    def __init__(self):
        self.calls = []            # (tool_name, arguments) for tools/call
        self.conversations = {}    # id -> create arguments
        self.mem0 = {}             # memory id -> {text, metadata}
        self.knowledge_base = {}   # memory id -> {text, metadata}
        self.messages = []         # conversation_add_message arguments
        self._seq = 0

    def _next(self, prefix):
        self._seq += 1
        return f"{prefix}-{self._seq}"

    # -- the transport seam -------------------------------------------------
    def rpc(self, method, params, notification=False):
        if notification:
            return None
        if method == "initialize":
            return {"protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {}}}
        if method != "tools/call":
            raise RuntimeError(f"unexpected method {method}")
        name = params["name"]
        args = params.get("arguments", {})
        self.calls.append((name, args))
        payload = getattr(self, f"tool_{name}")(args)
        return {"content": [{"type": "text", "text": json.dumps(payload)}],
                "isError": False}

    # -- tools ----------------------------------------------------------------
    def tool_conversation_create(self, args):
        cid = self._next("conv")
        self.conversations[cid] = args
        return {"id": cid}

    def tool_datapack_list(self, args):
        if not args.get("conversation_id"):
            # The live server's trap: an error payload in a 200 result.
            return {"error": "conversation_id_required"}
        return {"datapacks": [{"id": "dp-1", "name": "meko_default_datapack"}]}

    def tool_memory_add(self, args):
        mid = self._next("mem")
        metadata = args.get("metadata")
        if isinstance(metadata, str):
            metadata = json.loads(metadata)
        self.mem0[mid] = {"text": args["text"], "metadata": metadata or {}}
        return {"results": [{"id": mid, "memory": args["text"], "event": "ADD"}]}

    def tool_memory_get_all(self, args):
        store = self.knowledge_base if args.get("promoted") else self.mem0
        results = [{"id": mid, "memory": entry["text"],
                    "metadata": entry["metadata"]}
                   for mid, entry in store.items()]
        return {"results": results, "total": len(results), "total_pages": 1}

    def tool_memory_promote(self, args):
        inserted, not_found = [], []
        for mid in args["memory_ids"]:
            if mid in self.mem0:
                self.knowledge_base[mid] = self.mem0.pop(mid)  # evicted
                inserted.append(mid)
            else:
                not_found.append(mid)
        return {"inserted_ids": inserted, "updated_ids": [],
                "not_found_ids": not_found}

    def _rank(self, store, query):
        q = _terms(query)
        ranked = []
        for mid, entry in store.items():
            doc = _terms(entry["text"])
            overlap = sum(1 for t in doc if t in q)
            if overlap:
                ranked.append((mid, entry, overlap / max(1, len(q))))
        ranked.sort(key=lambda item: item[2], reverse=True)
        return ranked

    def tool_memory_search(self, args):
        return {"results": [
            {"id": mid, "memory": entry["text"], "score": score,
             "metadata": entry["metadata"]}
            for mid, entry, score in self._rank(self.mem0, args["query"])]}

    def tool_knowledgebase_search(self, args):
        return {"results": [
            {"id": mid, "content": entry["text"], "rerank_score": score,
             "metadata": {**entry["metadata"], "memory_id": mid}}
            for mid, entry, score in self._rank(self.knowledge_base,
                                                args["query"])]}

    def tool_conversation_add_message(self, args):
        self.messages.append(args)
        return {"message_id": self._next("msg")}

    # -- assertions helpers -----------------------------------------------------
    def tool_calls(self, name):
        return [args for tool, args in self.calls if tool == name]


ENTITY_VALUE = {"entity_kind": "device", "entity_value": "DEV-R7",
                "verdict": "confirmed_fraud", "case_id": "CASE-0076",
                "closed_by": "analyst"}
ENTITY_KEY = "entity:device:DEV-R7"
ENTITY_TAGS = ["entity", "device", "confirmed_fraud"]


def make_store(server):
    store = MekoContextStore(api_key="fake-key")
    store._rpc = server.rpc
    return store


class TestMekoAdapterSurface(unittest.TestCase):
    def setUp(self):
        self.server = FakeMekoServer()
        self.store = make_store(self.server)

    def test_healthcheck_creates_conversation_before_datapack_list(self):
        self.assertTrue(self.store.healthcheck())
        names = [tool for tool, _ in self.server.calls]
        self.assertEqual(names[0], "conversation_create")
        list_args = self.server.tool_calls("datapack_list")[0]
        self.assertEqual(list_args["conversation_id"],
                         next(iter(self.server.conversations)))
        self.assertEqual(self.store.datapack_id, "dp-1")

    def test_bare_datapack_list_error_payload_raises(self):
        with self.assertRaises(RuntimeError):
            self.store._call_tool("datapack_list", {})

    def test_put_memory_uses_real_memory_add_shape(self):
        self.store.put_memory("private", ENTITY_KEY, ENTITY_VALUE, ENTITY_TAGS)
        (args,) = self.server.tool_calls("memory_add")
        self.assertNotIn("content", args)   # the old, assumed envelope
        self.assertNotIn("scope", args)     # no scope on the wire
        self.assertIn("conversation_id", args)
        self.assertEqual(args["agent_id"], "fraudsoc")
        self.assertIn("DEV-R7", args["text"])
        self.assertIn("confirmed_fraud", args["text"])
        metadata = json.loads(args["metadata"])
        self.assertEqual(metadata["entity_key"], ENTITY_KEY)
        self.assertEqual(metadata["entity_value"], "DEV-R7")
        # The id from the add result is cached for the promote step.
        self.assertEqual(list(self.store._memory_ids.values()),
                         list(self.server.mem0.keys()))

    def test_promote_sends_memory_ids_not_the_key(self):
        self.store.put_memory("private", ENTITY_KEY, ENTITY_VALUE, ENTITY_TAGS)
        expected_id = next(iter(self.server.mem0))
        self.assertTrue(self.store.promote_memory(ENTITY_KEY))
        (args,) = self.server.tool_calls("memory_promote")
        self.assertEqual(args["memory_ids"], [expected_id])
        self.assertNotEqual(args["memory_ids"], [ENTITY_KEY])
        self.assertIn("conversation_id", args)
        # One-way: evicted from mem0, present in the knowledge base.
        self.assertEqual(self.server.mem0, {})
        self.assertEqual(len(self.server.knowledge_base), 1)

    def test_promote_finds_id_via_memory_get_all(self):
        self.store.put_memory("private", ENTITY_KEY, ENTITY_VALUE, ENTITY_TAGS)
        # A fresh adapter instance (new process) never saw the add result.
        other = make_store(self.server)
        self.assertEqual(other._memory_ids, {})
        other.promote_memory(ENTITY_KEY)
        self.assertEqual(len(self.server.tool_calls("memory_get_all")), 1)
        (args,) = self.server.tool_calls("memory_promote")
        self.assertEqual(len(args["memory_ids"]), 1)
        self.assertEqual(len(self.server.knowledge_base), 1)

    def test_search_shared_queries_knowledgebase_not_mem0(self):
        self.store.put_memory("private", ENTITY_KEY, ENTITY_VALUE, ENTITY_TAGS)
        self.store.promote_memory(ENTITY_KEY)
        self.server.calls.clear()
        result = self.store.search_memory("device DEV-R7 confirmed_fraud",
                                          scopes=("shared",))
        (kb_args,) = self.server.tool_calls("knowledgebase_search")
        self.assertEqual(kb_args["datapack_id"], "dp-1")
        self.assertIn("conversation_id", kb_args)
        self.assertEqual(self.server.tool_calls("memory_search"), [])
        self.assertEqual(len(result.hits), 1)
        hit = result.hits[0]
        self.assertEqual(hit.scope, "shared")
        self.assertEqual(hit.value["entity_value"], "DEV-R7")
        self.assertEqual(hit.value["verdict"], "confirmed_fraud")

    def test_search_private_queries_mem0_only(self):
        self.store.put_memory("private", ENTITY_KEY, ENTITY_VALUE, ENTITY_TAGS)
        self.server.calls.clear()
        result = self.store.search_memory("device DEV-R7 confirmed_fraud",
                                          scopes=("private",))
        self.assertEqual(len(self.server.tool_calls("memory_search")), 1)
        self.assertEqual(self.server.tool_calls("knowledgebase_search"), [])
        self.assertEqual(len(result.hits), 1)
        self.assertEqual(result.hits[0].scope, "private")

    def test_conversation_message_uses_interaction_pair(self):
        self.store.add_conversation_message(
            "CASE-0076", "velocity", "[velocity] burst: 14 txns in 5 min")
        (args,) = self.server.tool_calls("conversation_add_message")
        self.assertNotIn("author", args)    # the old, assumed shape
        self.assertNotIn("content", args)
        self.assertEqual(args["input"], "velocity")
        self.assertEqual(args["output"], "[velocity] burst: 14 txns in 5 min")
        metadata = json.loads(args["metadata"])
        self.assertEqual(metadata["case_id"], "CASE-0076")
        # The case conversation was created first, titled after the case.
        titles = [c["title"] for c in self.server.conversations.values()]
        self.assertTrue(any("CASE-0076" in t for t in titles))
        self.assertEqual(args["conversation_id"],
                         next(cid for cid, c in self.server.conversations.items()
                              if "CASE-0076" in c["title"]))

    def test_trace_rides_in_reasoning_and_metadata(self):
        trace = DecisionTrace(
            case_id="CASE-0083", txn_id="TXN-0084", ts="2026-12-02T17:00:00",
            agent_steps=[{"agent": "memory",
                          "signals": ["memory_hit_confirmed_attacker"]}],
            verdict={"disposition": "BLOCK", "rule_fired": "block_rule",
                     "score": 100.0, "rationale": "known attacker returned"},
            context_tokens_sent=200, context_tokens_naive=3000)
        self.store.add_trace(trace)
        (args,) = self.server.tool_calls("conversation_add_message")
        self.assertEqual(args["reasoning"], "known attacker returned")
        self.assertIn("BLOCK", args["output"])
        metadata = json.loads(args["metadata"])
        self.assertEqual(metadata["kind"], "decision_trace")
        self.assertEqual(metadata["trace"]["txn_id"], "TXN-0084")
        # ...and the trace is still readable from the local mirror.
        self.assertEqual(self.store.get_traces("CASE-0083")[0]["txn_id"],
                         "TXN-0084")

    def test_memory_agent_catches_returning_attacker_via_knowledgebase(self):
        self.store.put_memory("private", ENTITY_KEY, ENTITY_VALUE, ENTITY_TAGS)
        self.store.promote_memory(ENTITY_KEY)
        txn = Transaction(
            txn_id="TXN-0084", ts=datetime(2026, 12, 2, 17, 0),
            account_id="ACC-999", amount=900.0, currency="USD",
            merchant="Electronics", merchant_category="electronics",
            card_id="CARD-999", device_id="DEV-R7", ip="203.0.113.9",
            ip_country="US", account_country="US", channel="web")
        signals = MemoryAgent().analyze(txn, self.store)
        self.assertEqual([s.name for s in signals],
                         ["memory_hit_confirmed_attacker"])


class TestMekoAdapterFallback(unittest.TestCase):
    def test_wire_failure_falls_back_to_local_mirror(self):
        def dead_rpc(method, params, notification=False):
            raise RuntimeError("connection refused")

        store = MekoContextStore(api_key="fake-key")
        store._rpc = dead_rpc
        store.put_memory("private", ENTITY_KEY, ENTITY_VALUE, ENTITY_TAGS)
        self.assertTrue(store.promote_memory(ENTITY_KEY))
        result = store.search_memory("device DEV-R7 confirmed_fraud",
                                     scopes=("shared",))
        self.assertEqual(len(result.hits), 1)
        self.assertEqual(result.hits[0].value["entity_value"], "DEV-R7")
        self.assertTrue(store.fallback_events)


if __name__ == "__main__":
    unittest.main()
