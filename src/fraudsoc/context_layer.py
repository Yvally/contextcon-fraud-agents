"""The context layer — the heart of the ContextCon entry.

Meko (YugabyteDB) gives agents one governed context with six parts:
conversations, memory, knowledge, artifacts, decision traces and learning.
This module mirrors that contract one-to-one behind a small interface:

- ``LocalContextStore`` — a self-contained implementation backed by SQLite
  (same relational shape as Meko's Postgres core). Runs anywhere, offline,
  which is what makes the demo reproducible for judges.
- ``MekoContextStore`` — an adapter that speaks to the real Meko MCP
  endpoint (``https://mcp.mekodata.ai/mcp``, bearer API key), aligned on
  the live tool surface verified on Dec 2, 2026: a conversation is
  created before anything else (``datapack_list`` requires one),
  ``memory_add`` writes plain text into the private mem0 store,
  ``memory_promote`` moves a memory by id into the shared knowledge
  base (evicting it from mem0), so shared retrieval goes through
  ``knowledgebase_search`` while ``memory_search`` serves the private
  scope only, and case threads / decision traces ride on
  ``conversation_add_message`` interaction pairs. It activates
  automatically when ``MEKO_API_KEY`` is present in the environment.

Both stores do relevance-scored retrieval: a search returns only the slice
of context that matches, together with the token cost of that slice versus
the naive "stuff the whole datapack into the prompt" cost. That metric is
printed by the demo and reported in the docs, because it is exactly the
effect Meko is built for (~93% fewer tokens sent).

Learning: analyst feedback writes memories in a private scope, and a
confirmation *promotes* them to shared memory, where every other agent can
find them on the next transaction. That promotion step is the whole point
of the fraud brief: "Remember the Attacker."
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Optional


def estimate_tokens(text: str) -> int:
    """Rough token estimate (chars / 4), good enough for relative metrics."""
    return max(1, math.ceil(len(text) / 4))


def _terms(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


@dataclass
class MemoryHit:
    key: str
    value: dict[str, Any]
    scope: str
    relevance: float
    tokens: int


@dataclass
class SearchResult:
    hits: list[MemoryHit] = field(default_factory=list)
    tokens_sent: int = 0
    tokens_naive: int = 0

    @property
    def savings_ratio(self) -> float:
        if self.tokens_naive == 0:
            return 0.0
        return 1.0 - (self.tokens_sent / self.tokens_naive)


class ContextStore:
    """Interface every context backend implements."""

    # -- transactions (the datapack's working set) -------------------------
    def record_transaction(self, txn) -> None: raise NotImplementedError
    def transactions_for_account(self, account_id: str, before: datetime) -> list: raise NotImplementedError
    def accounts_for_entity(self, kind: str, value: str) -> list[str]: raise NotImplementedError
    def all_transactions(self) -> list: raise NotImplementedError

    # -- memory (private -> shared, promotable) ----------------------------
    def put_memory(self, scope: str, key: str, value: dict, tags: list[str]) -> None: raise NotImplementedError
    def promote_memory(self, key: str) -> bool: raise NotImplementedError
    def search_memory(self, query: str, scopes: Iterable[str] = ("shared",)) -> SearchResult: raise NotImplementedError

    # -- knowledge (playbooks, typologies) ---------------------------------
    def put_knowledge(self, doc_id: str, title: str, text: str, tags: list[str]) -> None: raise NotImplementedError
    def search_knowledge(self, query: str) -> SearchResult: raise NotImplementedError

    # -- conversations (case threads, verbatim) -----------------------------
    def add_conversation_message(self, case_id: str, author: str, text: str) -> None: raise NotImplementedError
    def get_conversation(self, case_id: str) -> list[dict]: raise NotImplementedError

    # -- artifacts (versioned outputs: case files) --------------------------
    def put_artifact(self, case_id: str, kind: str, payload: dict) -> int: raise NotImplementedError
    def get_artifact(self, case_id: str, kind: str) -> Optional[dict]: raise NotImplementedError

    # -- decision traces -----------------------------------------------------
    def add_trace(self, trace) -> None: raise NotImplementedError
    def get_traces(self, case_id: str) -> list[dict]: raise NotImplementedError

    # -- cases ---------------------------------------------------------------
    def put_case(self, case) -> None: raise NotImplementedError
    def get_case(self, case_id: str) -> Optional[dict]: raise NotImplementedError
    def cases_for_entity(self, kind: str, value: str) -> list[str]: raise NotImplementedError


class LocalContextStore(ContextStore):
    """SQLite implementation. One file = one datapack."""

    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS transactions(
                txn_id TEXT PRIMARY KEY, ts TEXT, account_id TEXT, amount REAL,
                currency TEXT, merchant TEXT, merchant_category TEXT,
                card_id TEXT, device_id TEXT, ip TEXT, ip_country TEXT,
                account_country TEXT, channel TEXT);
            CREATE TABLE IF NOT EXISTS memories(
                key TEXT PRIMARY KEY, scope TEXT, value TEXT, tags TEXT);
            CREATE TABLE IF NOT EXISTS knowledge(
                doc_id TEXT PRIMARY KEY, title TEXT, text TEXT, tags TEXT);
            CREATE TABLE IF NOT EXISTS conversations(
                case_id TEXT, seq INTEGER, author TEXT, text TEXT, ts TEXT);
            CREATE TABLE IF NOT EXISTS artifacts(
                case_id TEXT, kind TEXT, version INTEGER, payload TEXT,
                PRIMARY KEY(case_id, kind, version));
            CREATE TABLE IF NOT EXISTS traces(
                case_id TEXT, txn_id TEXT, payload TEXT);
            CREATE TABLE IF NOT EXISTS cases(
                case_id TEXT PRIMARY KEY, txn_id TEXT, payload TEXT);
            """
        )
        self.db.commit()

    # -- transactions -------------------------------------------------------
    def record_transaction(self, txn) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO transactions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (txn.txn_id, txn.ts.isoformat(), txn.account_id, txn.amount,
             txn.currency, txn.merchant, txn.merchant_category, txn.card_id,
             txn.device_id, txn.ip, txn.ip_country, txn.account_country,
             txn.channel),
        )
        self.db.commit()

    def _row_to_txn(self, row) -> Any:
        from .models import Transaction
        return Transaction(
            txn_id=row["txn_id"], ts=datetime.fromisoformat(row["ts"]),
            account_id=row["account_id"], amount=row["amount"],
            currency=row["currency"], merchant=row["merchant"],
            merchant_category=row["merchant_category"], card_id=row["card_id"],
            device_id=row["device_id"], ip=row["ip"],
            ip_country=row["ip_country"], account_country=row["account_country"],
            channel=row["channel"])

    def transactions_for_account(self, account_id: str, before: datetime) -> list:
        rows = self.db.execute(
            "SELECT * FROM transactions WHERE account_id=? AND ts<? ORDER BY ts",
            (account_id, before.isoformat())).fetchall()
        return [self._row_to_txn(r) for r in rows]

    def all_transactions(self) -> list:
        rows = self.db.execute("SELECT * FROM transactions ORDER BY ts").fetchall()
        return [self._row_to_txn(r) for r in rows]

    def accounts_for_entity(self, kind: str, value: str) -> list[str]:
        col = {"device": "device_id", "ip": "ip", "card": "card_id",
               "account": "account_id"}[kind]
        rows = self.db.execute(
            f"SELECT DISTINCT account_id FROM transactions WHERE {col}=?",
            (value,)).fetchall()
        return [r["account_id"] for r in rows]

    # -- memory ---------------------------------------------------------------
    def put_memory(self, scope: str, key: str, value: dict, tags: list[str]) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO memories VALUES (?,?,?,?)",
            (key, scope, json.dumps(value), json.dumps(tags)))
        self.db.commit()

    def promote_memory(self, key: str) -> bool:
        cur = self.db.execute(
            "UPDATE memories SET scope='shared' WHERE key=?", (key,))
        self.db.commit()
        return cur.rowcount > 0

    def _search(self, table: str, query: str, scopes: Optional[Iterable[str]]) -> SearchResult:
        q_terms = set(_terms(query))
        if table == "memories":
            if scopes:
                marks = ",".join("?" for _ in scopes)
                rows = self.db.execute(
                    f"SELECT * FROM memories WHERE scope IN ({marks})",
                    tuple(scopes)).fetchall()
            else:
                rows = self.db.execute("SELECT * FROM memories").fetchall()
            corpus = [(r["key"], r["value"] + " " + r["tags"],
                       json.loads(r["value"]), r["scope"]) for r in rows]
        else:
            rows = self.db.execute("SELECT * FROM knowledge").fetchall()
            corpus = [(r["doc_id"], r["title"] + " " + r["text"] + " " + r["tags"],
                       {"title": r["title"], "text": r["text"]}, "shared")
                      for r in rows]
        naive = sum(estimate_tokens(text) for _, text, _, _ in corpus)
        hits: list[MemoryHit] = []
        for key, text, value, scope in corpus:
            doc_terms = _terms(text)
            if not doc_terms:
                continue
            overlap = sum(1 for t in doc_terms if t in q_terms)
            relevance = overlap / max(1, len(q_terms))
            if relevance > 0:
                hits.append(MemoryHit(key=key, value=value, scope=scope,
                                      relevance=round(relevance, 3),
                                      tokens=estimate_tokens(text)))
        hits.sort(key=lambda h: h.relevance, reverse=True)
        hits = hits[:8]
        return SearchResult(hits=hits,
                            tokens_sent=sum(h.tokens for h in hits),
                            tokens_naive=naive)

    def search_memory(self, query: str, scopes: Iterable[str] = ("shared",)) -> SearchResult:
        return self._search("memories", query, scopes)

    # -- knowledge --------------------------------------------------------------
    def put_knowledge(self, doc_id: str, title: str, text: str, tags: list[str]) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO knowledge VALUES (?,?,?,?)",
            (doc_id, title, text, json.dumps(tags)))
        self.db.commit()

    def search_knowledge(self, query: str) -> SearchResult:
        return self._search("knowledge", query, None)

    # -- conversations ------------------------------------------------------------
    def add_conversation_message(self, case_id: str, author: str, text: str) -> None:
        seq = self.db.execute(
            "SELECT COALESCE(MAX(seq),0)+1 AS s FROM conversations WHERE case_id=?",
            (case_id,)).fetchone()["s"]
        self.db.execute(
            "INSERT INTO conversations VALUES (?,?,?,?,?)",
            (case_id, seq, author, text, datetime.now().isoformat()))
        self.db.commit()

    def get_conversation(self, case_id: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT author, text, ts FROM conversations WHERE case_id=? ORDER BY seq",
            (case_id,)).fetchall()
        return [dict(r) for r in rows]

    # -- artifacts ------------------------------------------------------------------
    def put_artifact(self, case_id: str, kind: str, payload: dict) -> int:
        version = self.db.execute(
            "SELECT COALESCE(MAX(version),0)+1 AS v FROM artifacts WHERE case_id=? AND kind=?",
            (case_id, kind)).fetchone()["v"]
        self.db.execute(
            "INSERT INTO artifacts VALUES (?,?,?,?)",
            (case_id, kind, version, json.dumps(payload)))
        self.db.commit()
        return version

    def get_artifact(self, case_id: str, kind: str) -> Optional[dict]:
        row = self.db.execute(
            "SELECT payload FROM artifacts WHERE case_id=? AND kind=? "
            "ORDER BY version DESC LIMIT 1", (case_id, kind)).fetchone()
        return json.loads(row["payload"]) if row else None

    # -- traces -----------------------------------------------------------------------
    def add_trace(self, trace) -> None:
        self.db.execute(
            "INSERT INTO traces VALUES (?,?,?)",
            (trace.case_id, trace.txn_id, json.dumps(trace.to_dict())))
        self.db.commit()

    def get_traces(self, case_id: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT payload FROM traces WHERE case_id=?", (case_id,)).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    # -- cases --------------------------------------------------------------------------
    def put_case(self, case) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO cases VALUES (?,?,?)",
            (case.case_id, case.txn_id, json.dumps(case.to_dict())))
        self.db.commit()

    def get_case(self, case_id: str) -> Optional[dict]:
        row = self.db.execute(
            "SELECT payload FROM cases WHERE case_id=?", (case_id,)).fetchone()
        return json.loads(row["payload"]) if row else None

    def cases_for_entity(self, kind: str, value: str) -> list[str]:
        rows = self.db.execute("SELECT case_id, payload FROM cases").fetchall()
        found = []
        for r in rows:
            payload = json.loads(r["payload"])
            blob = json.dumps(payload)
            if value in blob:
                found.append(r["case_id"])
        return found


def _coerce_metadata(raw: Any) -> dict:
    """MCP tools return metadata either as an object or as a JSON string."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _extract_list(payload: Any, keys: tuple[str, ...]) -> list:
    """Pull the item list out of a tool payload, whatever key it uses."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in keys:
            items = payload.get(key)
            if isinstance(items, list):
                return items
    return []


def _extract_id(payload: Any) -> Optional[str]:
    """Find the id a create/add call returned (top level or under results)."""
    if isinstance(payload, dict):
        if payload.get("id"):
            return str(payload["id"])
        for key in ("results", "items", "data"):
            for item in _extract_list(payload, (key,)):
                if isinstance(item, dict) and item.get("id"):
                    return str(item["id"])
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        if payload[0].get("id"):
            return str(payload[0]["id"])
    return None


class MekoContextStore(LocalContextStore):
    """Adapter for the real Meko context engine, over its MCP endpoint.

    Aligned on the live server surface verified on Dec 2, 2026 (57 tools;
    see docs/ARCHITECTURE.md, "Live Meko surface", and BUILD-LOG.md).
    The differences from a naive reading of the tool names:

    - Almost every call needs a ``conversation_id`` (a bare
      ``datapack_list`` answers with a ``conversation_id_required``
      error payload), so the adapter lazily creates one session
      conversation, plus one conversation per case.
    - ``memory_add`` takes ``{text, conversation_id, agent_id?,
      metadata?}`` — plain text, no scope. A memory starts private in
      the mem0 store; the structured entity fields ride in ``metadata``.
    - ``memory_promote`` takes ``{conversation_id, memory_ids[]}`` and
      is one-way: the memory moves into the tenant knowledge base and
      is *evicted from mem0*.
    - Because of that eviction, shared-scope retrieval queries the
      knowledge base (``knowledgebase_search``); ``memory_search`` only
      ever sees the private mem0 scope.
    - ``conversation_add_message`` takes an interaction pair
      ``{conversation_id, input, output, reasoning?, metadata?}``;
      decision traces ride in ``reasoning`` + ``metadata`` (there is no
      dedicated trace tool).

    The local SQLite mirror (inherited) still holds the working set and
    receives every write first, so any call Meko cannot serve falls
    back to the mirror and the fallback is recorded in
    ``fallback_events`` — a fraud pipeline must never go blind silently.
    """

    MCP_URL = "https://mcp.mekodata.ai/mcp"
    AGENT_ID = "fraudsoc"

    def __init__(self, api_key: str, path: str = ":memory:", datapack: Optional[str] = None):
        super().__init__(path)
        self.api_key = api_key
        self.datapack = datapack  # name or id of the datapack to use, if pinned
        self.datapack_id: Optional[str] = None
        self._rpc_id = 0
        self._session_id: Optional[str] = None
        self._initialized = False
        self._conversation_id: Optional[str] = None
        self._case_conversations: dict[str, str] = {}
        self._memory_ids: dict[str, str] = {}
        self._datapacks: Optional[list] = None
        self.fallback_events: list[str] = []

    # -- transport ---------------------------------------------------------
    def _rpc(self, method: str, params: dict, notification: bool = False) -> Any:
        """One JSON-RPC round trip. This is the only network seam; tests
        replace it with a fake and exercise everything above it."""
        body_dict: dict[str, Any] = {"jsonrpc": "2.0", "method": method,
                                     "params": params}
        if not notification:
            self._rpc_id += 1
            body_dict["id"] = self._rpc_id
        headers = {"Authorization": f"Bearer {self.api_key}",
                   "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream",
                   "User-Agent": "fraudsoc-contextcon/1.1"}
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        req = urllib.request.Request(self.MCP_URL,
                                     data=json.dumps(body_dict).encode(),
                                     method="POST", headers=headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            session = resp.headers.get("Mcp-Session-Id")
            if session:
                self._session_id = session
            raw = resp.read().decode()
        if notification:
            return None
        payload = self._decode_rpc(raw)
        if "error" in payload:
            raise RuntimeError(f"Meko {method} errored: {payload['error']}")
        return payload.get("result")

    @staticmethod
    def _decode_rpc(raw: str) -> dict:
        raw = raw.strip()
        if raw.startswith("{"):
            return json.loads(raw)
        for line in raw.splitlines():  # server-sent events framing
            if line.startswith("data:"):
                try:
                    msg = json.loads(line[5:].strip())
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict) and ("result" in msg or "error" in msg):
                    return msg
        raise RuntimeError("Meko returned an unreadable response")

    def _initialize(self) -> None:
        self._rpc("initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "fraudsoc-contextcon", "version": "1.1"}})
        try:
            self._rpc("notifications/initialized", {}, notification=True)
        except Exception:
            pass  # a refused notification must not block the tool calls
        self._initialized = True

    def _call_tool(self, name: str, arguments: dict) -> Any:
        """Call one MCP tool and return its own payload, unwrapped.

        Raises on transport errors, on JSON-RPC errors, on ``isError``
        results, and on the server's habit of returning an error payload
        (e.g. ``conversation_id_required``) inside a successful result —
        callers treat all of these as "the wire failed" and fall back.
        """
        if not self._initialized:
            self._initialize()
        result = self._rpc("tools/call", {"name": name, "arguments": arguments})
        if isinstance(result, dict) and result.get("isError"):
            raise RuntimeError(f"Meko tool {name} errored: {result}")
        payload = self._unwrap(result)
        if isinstance(payload, dict) and payload.get("error"):
            raise RuntimeError(f"Meko tool {name} errored: {payload['error']}")
        return payload

    @staticmethod
    def _unwrap(result: Any) -> Any:
        """Reduce an MCP tool result to the tool's payload: a
        structuredContent object, the JSON in the first text content
        item (the live server's shape), or the bare result itself."""
        if isinstance(result, dict):
            structured = result.get("structuredContent")
            if isinstance(structured, dict):
                return structured
            content = result.get("content")
            if isinstance(content, list):
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "text":
                        try:
                            return json.loads(item.get("text", ""))
                        except (json.JSONDecodeError, TypeError):
                            return item.get("text", "")
        return result

    # -- conversations (a prerequisite for nearly every other call) --------
    def _create_conversation(self, title: str, metadata: dict) -> str:
        result = self._call_tool("conversation_create", {
            "agent_id": self.AGENT_ID,
            "title": title,
            "metadata": json.dumps(metadata)})
        conversation_id = _extract_id(result)
        if not conversation_id:
            raise RuntimeError(
                f"conversation_create returned no id: {result!r}")
        return conversation_id

    def _session_conversation(self) -> str:
        if self._conversation_id is None:
            self._conversation_id = self._create_conversation(
                "FraudSOC session", {"source": "fraudsoc", "kind": "session"})
        return self._conversation_id

    def _case_conversation(self, case_id: str) -> str:
        if case_id not in self._case_conversations:
            self._case_conversations[case_id] = self._create_conversation(
                f"FraudSOC case {case_id}",
                {"source": "fraudsoc", "kind": "case", "case_id": case_id})
        return self._case_conversations[case_id]

    # -- datapack ------------------------------------------------------------
    def _resolve_datapack(self) -> Optional[str]:
        if self.datapack_id:
            return self.datapack_id
        if self._datapacks is None:
            result = self._call_tool("datapack_list", {
                "conversation_id": self._session_conversation()})
            self._datapacks = _extract_list(
                result, ("datapacks", "items", "results", "data"))
        chosen = None
        for pack in self._datapacks:
            if not isinstance(pack, dict):
                continue
            if self.datapack and self.datapack in (pack.get("id"), pack.get("name")):
                chosen = pack
                break
            if chosen is None:
                chosen = pack
        if chosen is not None:
            found = chosen.get("id") or chosen.get("datapack_id")
            self.datapack_id = str(found) if found else None
        return self.datapack_id

    def healthcheck(self) -> bool:
        try:
            self._call_tool("datapack_list", {
                "conversation_id": self._session_conversation()})
            self._resolve_datapack()
            return True
        except Exception:
            return False

    # -- memory ---------------------------------------------------------------
    @staticmethod
    def _memory_text(key: str, value: dict, tags: list[str]) -> str:
        """Plain-text rendering of an entity memory. The entity kind, the
        entity value and the verdict stay verbatim so hybrid retrieval
        finds the memory with the same words the MemoryAgent queries."""
        kind = value.get("entity_kind", "entity")
        entity_value = value.get("entity_value", key)
        verdict = value.get("verdict", "")
        text = f"{kind} {entity_value} {verdict}".strip()
        if value.get("case_id"):
            text += f" in case {value['case_id']}"
        return text + f" (FraudSOC memory {key}; tags: {', '.join(tags)})"

    def put_memory(self, scope: str, key: str, value: dict, tags: list[str]) -> None:
        super().put_memory(scope, key, value, tags)
        try:
            result = self._call_tool("memory_add", {
                "text": self._memory_text(key, value, tags),
                "conversation_id": self._session_conversation(),
                "agent_id": self.AGENT_ID,
                # No scope on the wire: a memory starts private in mem0.
                # The structured fields (and the intended scope) ride in
                # metadata, which is how retrieval rebuilds the value.
                "metadata": json.dumps({
                    "entity_key": key, "scope": scope, "tags": tags, **value})})
            memory_id = _extract_id(result)
            if memory_id:
                self._memory_ids[key] = memory_id
        except Exception as exc:  # never lose a memory because the wire failed
            self.fallback_events.append(f"put_memory {key}: {exc}")

    def _find_memory_id(self, key: str) -> Optional[str]:
        """Locate a memory's mem0 id by its entity key (first page of
        memory_get_all) — needed to promote a memory written by an
        earlier process, whose id this instance never saw."""
        result = self._call_tool("memory_get_all", {
            "conversation_id": self._session_conversation()})
        for entry in _extract_list(result, ("memories", "items", "results", "data")):
            if not isinstance(entry, dict):
                continue
            meta = _coerce_metadata(entry.get("metadata"))
            text = entry.get("memory") or entry.get("text") or ""
            if meta.get("entity_key") == key or key in text:
                if entry.get("id"):
                    self._memory_ids[key] = str(entry["id"])
                    return self._memory_ids[key]
        return None

    def promote_memory(self, key: str) -> bool:
        ok = super().promote_memory(key)
        try:
            memory_id = self._memory_ids.get(key) or self._find_memory_id(key)
            if memory_id is None:
                self.fallback_events.append(
                    f"promote_memory {key}: no mem0 id found on Meko")
                return ok
            # Promotion is by id, and one-way: the memory leaves mem0
            # for the shared knowledge base (see search_memory).
            self._call_tool("memory_promote", {
                "conversation_id": self._session_conversation(),
                "memory_ids": [memory_id]})
        except Exception as exc:
            self.fallback_events.append(f"promote_memory {key}: {exc}")
        return ok

    # -- retrieval --------------------------------------------------------------
    @staticmethod
    def _to_memory_hit(raw: Any, scope: str) -> MemoryHit:
        raw = raw if isinstance(raw, dict) else {"text": str(raw)}
        meta = _coerce_metadata(raw.get("metadata"))
        text = (raw.get("text") or raw.get("content") or raw.get("memory")
                or raw.get("chunk") or "")
        value = {field: meta[field] for field in
                 ("entity_kind", "entity_value", "verdict", "case_id", "closed_by")
                 if field in meta}
        if "entity_value" not in value:
            # Bare-text hit: recover the entity from the FraudSOC text
            # rendering rather than dropping the hit on the floor.
            match = re.search(r"entity:(device|ip|card):(\S+)", text)
            if match:
                value["entity_kind"] = match.group(1)
                value["entity_value"] = match.group(2).rstrip(");,")
            if "confirmed_fraud" in text:
                value.setdefault("verdict", "confirmed_fraud")
        score = raw.get("rerank_score", raw.get("score", 0.0))
        try:
            relevance = float(score)
        except (TypeError, ValueError):
            relevance = 0.0
        key = meta.get("entity_key") or raw.get("id") or ""
        return MemoryHit(key=str(key), value=value, scope=scope,
                         relevance=round(relevance, 3),
                         tokens=estimate_tokens(text or json.dumps(value)))

    def _search_shared(self, query: str) -> list[MemoryHit]:
        """Shared scope lives in the knowledge base: promotion evicted
        the promoted memories from mem0, so memory_search cannot see
        them. This is the query that catches the returning attacker."""
        datapack_id = self._resolve_datapack()
        if not datapack_id:
            raise RuntimeError("no datapack resolved for knowledgebase_search")
        result = self._call_tool("knowledgebase_search", {
            "query": query,
            "conversation_id": self._session_conversation(),
            "datapack_id": datapack_id})
        return [self._to_memory_hit(raw, "shared")
                for raw in _extract_list(
                    result, ("hits", "results", "documents", "chunks", "data"))]

    def _search_private(self, query: str) -> list[MemoryHit]:
        """Private scope is the mem0 store, the only thing
        memory_search ever searches."""
        result = self._call_tool("memory_search", {
            "query": query,
            "conversation_id": self._session_conversation()})
        return [self._to_memory_hit(raw, "private")
                for raw in _extract_list(
                    result, ("results", "hits", "memories", "data"))]

    def search_memory(self, query: str, scopes: Iterable[str] = ("shared",)) -> SearchResult:
        scopes = tuple(scopes)
        if not query.strip():
            # Token-accounting path (the orchestrator asks for the
            # corpus size): there is no meaningful remote query for an
            # empty string, and the mirror knows the corpus.
            return super().search_memory(query, scopes)
        try:
            hits: list[MemoryHit] = []
            if "shared" in scopes:
                hits.extend(self._search_shared(query))
            if "private" in scopes:
                hits.extend(self._search_private(query))
        except Exception as exc:
            self.fallback_events.append(f"search_memory {query!r}: {exc}")
            return super().search_memory(query, scopes)
        hits.sort(key=lambda h: h.relevance, reverse=True)
        hits = hits[:8]
        return SearchResult(
            hits=hits,
            tokens_sent=sum(h.tokens for h in hits),
            tokens_naive=super().search_memory(query, scopes).tokens_naive)

    # -- conversations & traces ---------------------------------------------------
    def add_conversation_message(self, case_id: str, author: str, text: str) -> None:
        super().add_conversation_message(case_id, author, text)
        try:
            # The real tool takes an interaction pair, not {author,
            # content}: the author rides in input/metadata, the finding
            # in output.
            self._call_tool("conversation_add_message", {
                "conversation_id": self._case_conversation(case_id),
                "input": author,
                "output": text,
                "metadata": json.dumps({
                    "case_id": case_id, "author": author,
                    "source": "fraudsoc"})})
        except Exception as exc:
            self.fallback_events.append(f"conversation {case_id}: {exc}")

    def add_trace(self, trace) -> None:
        super().add_trace(trace)
        try:
            # No dedicated trace tool exists: the trace rides in the
            # case conversation, verdict summary as the interaction,
            # rationale in reasoning, the full trace in metadata.
            verdict = trace.verdict or {}
            self._call_tool("conversation_add_message", {
                "conversation_id": self._case_conversation(trace.case_id),
                "input": f"Decision trace for transaction {trace.txn_id}",
                "output": (f"{verdict.get('disposition', '?')} "
                           f"(rule: {verdict.get('rule_fired', '?')}, "
                           f"score: {verdict.get('score', '?')})"),
                "reasoning": verdict.get("rationale", ""),
                "metadata": json.dumps({
                    "case_id": trace.case_id, "kind": "decision_trace",
                    "trace": trace.to_dict()})})
        except Exception as exc:
            self.fallback_events.append(f"trace {trace.case_id}: {exc}")


def open_context(path: str = ":memory:") -> ContextStore:
    """Factory: real Meko when a key is configured, local store otherwise."""
    key = os.environ.get("MEKO_API_KEY")
    if key:
        store = MekoContextStore(api_key=key, path=path)
        if store.healthcheck():
            return store
        # Meko unreachable: run on the local mirror and say so in the log.
        store.fallback_events.append("healthcheck failed at startup; local mirror active")
        return store
    return LocalContextStore(path)
