# FraudSOC — Architecture

## Doctrine before code

FraudSOC is a SOC transplanted into payments. Three operational rules from
security operations drive every design choice:

1. **An alert is a purchase of human attention.** It is paid for in analyst
   minutes, and the currency is finite. The system therefore prices every
   disposition (`scoring.ANALYST_MINUTES`) and reports total spend.
2. **Single detectors lie; corroboration tells the truth.** Travellers
   trigger geo rules. Salary day triggers velocity rules. New phones
   trigger device rules. Escalation requires *independent signal families*
   to agree — the conjunctive rule.
3. **The team's memory is the moat.** Attackers iterate faster than rules
   committees. The only durable advantage is that what one analyst learned
   at 09:00 protects every transaction at 09:01. That is the feedback loop,
   and it is why the context layer — not any single model — is the core of
   this system.

## Pipeline

`Orchestrator.process(txn)`:

1. The transaction is recorded in the shared context.
2. **MemoryAgent** runs first: it queries shared memory for the
   transaction's device, IP and card. A hit on a *confirmed* attacker is
   the highest-weight signal in the system (40 pts × 0.95).
3. **VelocityAgent** (rate/shape: bursts, card-testing probes, amount
   anomalies vs. the account's own median), **DeviceIPAgent** (device
   continuity, geo mismatch, impossible travel, anonymizer ranges,
   cross-account device sharing), **LinkAnalysisAgent** (entity-graph:
   shared infrastructure, ring density, links to confirmed cases) emit
   signals. Each agent posts its findings to the case *conversation* in
   the context layer, so later agents — and humans — read the same thread.
4. **RiskEngine** sums confidence-weighted points (cap 100), counts
   distinct families, applies the disposition rules.
5. On ESCALATE/BLOCK, **InvestigatorAgent** builds the case file:
   narrative assembled from the structured evidence, playbook references
   pulled from knowledge, linked cases, recommended actions, and a
   "what would change this verdict" line. Stored as a versioned artifact.
6. A **DecisionTrace** (agent steps, signals, rule fired, rationale,
   context tokens sent vs. naive) is stored for every transaction.
7. **AnalystFeedback.close_case** writes the outcome back: entities are
   saved as memories; on a confirmed verdict, attacker infrastructure is
   *promoted* to shared memory (see promotion policy).

## The conjunctive rule (scoring.py)

| Condition | Disposition |
|---|---|
| score ≥ 85 and ≥ 2 families | BLOCK |
| score ≥ 60 and ≥ 2 families | ESCALATE |
| confirmed-attacker memory hit + ≥ 2 families + score ≥ 40 | ESCALATE (`remember_the_attacker`) |
| score ≥ 35, or score ≥ 25 with ≥ 2 families | MONITOR |
| otherwise | AUTO_CLEAR |

Signal families: `velocity`, `behaviour`, `device_ip`, `link`, `memory`.
Points are per-signal, multiplied by the emitting agent's confidence.

## Promotion policy (feedback.py)

The detail that keeps the learning loop from hurting customers:

- **Device and IP**: always promoted on confirmation — that is attacker
  infrastructure.
- **Card**: promoted *only* when the card itself is the weapon — a
  card-testing case, or one card shared across accounts. In an account
  takeover, the card belongs to the victim; promoting it would flag the
  victim's own next legitimate purchase (the demo's phase 2 proves the
  victim's account transacts cleanly after its ATO case is confirmed).
- The **account** is never treated as an attacker entity: in a confirmed
  case, the account is the victim, and the link agent explicitly skips it.

## Context layer = Meko's six parts

| Meko part | FraudSOC usage |
|---|---|
| Conversations | One thread per case; every agent posts findings there; the analyst's closure note lands in the same thread. |
| Memory | Attacker entities, private on write, promoted to shared on analyst confirmation. Searched with relevance scoring before every decision. |
| Knowledge | Fraud playbooks (ATO, card testing, rings, triage economics); the investigator cites the matching playbooks in each case file. |
| Artifacts | Versioned case files (`case_file` artifact per case). |
| Decision traces | One trace per transaction: agent steps, signals, rule, rationale, token cost of context used. |
| Learning | The feedback loop itself: outcomes change what the memory holds, which changes future verdicts — measurable in the demo (phase 2 catch). |

Two implementations behind the `ContextStore` interface:

- **LocalContextStore** (SQLite): same tables Meko's Postgres core would
  hold; makes the demo and tests deterministic and offline.
- **MekoContextStore**: speaks MCP JSON-RPC to
  `https://mcp.mekodata.ai/mcp` with the project's API key; memory
  writes and promotion, shared-scope retrieval (through the knowledge
  base — see below), case conversations and decision traces go to
  Meko, with a logged local fallback if the wire fails. Activated by
  `MEKO_API_KEY`.

Retrieval is relevance-scored in both: a memory search returns the top
matching slice and reports `tokens_sent` vs. `tokens_naive` (whole
corpus). The demo's scoreboard prints the ratio (~92% saved on the demo
corpus) — the same effect Meko publishes for datapack retrieval.

### Live Meko surface — verified Dec 2, 2026

The adapter was first written against the documented tool names before
the first live call. The real MCP server (57 tools) differs in argument
shapes and in one semantic that matters. A full live validation
(write → promote → retrieve → trace, in `meko_default_datapack`) is
recorded in `BUILD-LOG.md`, and `MekoContextStore` was aligned to the
mapping below on Dec 2, 2026 — the correspondence is covered by unit
tests against a fake MCP transport in `tests/test_meko_adapter.py`
(no network). The mapping:

- **Healthcheck / discovery:** `datapack_list` needs a
  `conversation_id` in practice (a bare call returns a
  `conversation_id_required` error payload). Create a conversation
  first, then list.
- **Memory write:** real call is `memory_add {text, conversation_id,
  agent_id?, metadata?}` — plain text, no `content` JSON envelope and
  no `scope`. A memory starts private in the mem0 store; `metadata`
  carries the structured entity fields (`entity_key`, verdict, case id).
- **Promotion:** real call is `memory_promote {conversation_id,
  memory_ids[]}` — IDs, not keys, obtained from the `memory_add` result
  or `memory_get_all`. Promotion is one-way: the memory moves into the
  tenant knowledge base + promoted collection and is **evicted from
  mem0**.
- **Shared-memory retrieval (the semantic that matters):** after
  promotion, `memory_search` no longer returns the entity memories,
  because it searches mem0 only. The promoted attacker memory is
  retrieved through `knowledgebase_search` (it came back as the #1 hit,
  rerank 0.99997, in the live run) or through `context_search`, whose
  knowledge-base bucket covers the promoted collection and which returns
  native `token_savings` (live: 200 sent of 3,000 total). The
  adapter's `search_memory` therefore queries the knowledge base for
  the shared scope and treats mem0 (`memory_search`) as the private
  scope only.
- **Conversations:** real call is `conversation_add_message
  {conversation_id, input, output, reasoning?, metadata?}` — an
  interaction pair, not `{author, content}`. Agent findings map to
  input/output pairs; the decision trace rides in `reasoning` +
  `metadata` (there is no dedicated trace tool). Conversation writes
  are also extracted into mem0 memories asynchronously (observed lag
  ~15-20 s), so a search issued immediately after a write can miss.
- **Artifacts:** `artifact_put` / `artifact_get` exist on the server;
  the adapter keeps case files local and this pair is untested live.

## Data model

`Transaction` (with `entities()` → account/card/device/ip),
`Signal` (agent, family, name, points, confidence, evidence),
`Verdict` (score, disposition, rule, rationale),
`CaseFile` (narrative, signals, linked cases, status),
`DecisionTrace` (steps, verdict, token accounting).

## Extending it

- **Real LLM investigator**: `InvestigatorAgent(llm_narrator=callable)` —
  the callable receives the structured case brief and returns prose;
  nothing else changes.
- **Real transaction feeds**: anything that can build a `Transaction`
  can stream into `Orchestrator.process`.
- **New signal families**: subclass `BaseAgent`, add to the orchestrator's
  agent list. The conjunctive rule automatically requires the new family
  to corroborate rather than page alone.
- **Threshold tuning**: all cut-offs live in `scoring.py` and are covered
  by `tests/test_scoring.py`.
