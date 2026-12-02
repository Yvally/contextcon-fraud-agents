# Build log — contextcon-fraud-agents

## 2026-12-02 — Research + build session 1

- Researched official ContextCon requirements on the HackerEarth page
  (YugabyteDB). Findings written to `docs/REQUIREMENTS.md`.
  Key facts: theme 03 "Remember the Attacker"; judging = Meko use 30%,
  impact 25%, technical 20%, innovation 15%, presentation 10%;
  submission = demo video < 5 min + public GitHub repo + optional docs;
  deadline Jan 17, 2027, 11:59 PM PT.
- Architecture decided: fraud run like a SOC. Triage-first pipeline,
  conjunctive escalation rule, false-positive economics, decision traces,
  shared attacker memory via a Meko-shaped context layer (local store for
  offline demo + Meko MCP adapter behind `MEKO_API_KEY`).
- Built the full project (see file tree in README). Demo and tests run below.

## 2026-12-02 — Build results (same session)

- First demo run caught two design bugs, both fixed and now covered by tests:
  (1) baselines sprawled past the attack window, starving the first ATO hit
  of history; (2) analyst feedback promoted the *victim's card* after an
  account takeover, which flagged the victim's own next purchase in phase 2.
  Fix = the promotion policy (attacker infrastructure always promoted; a
  card only when the card itself is the weapon) + the link agent never
  treats the case's account (the victim) as an attacker entity.
- Final demo run: 84 transactions, 5 escalations/blocks, **precision 100%
  (0 false positives)**, **99.9% of attempted fraud value caught**
  ($14,100 / $14,110.80), **93% analyst time saved** vs review-everything
  (150 vs 2,100 minutes), **92% context tokens saved** by relevance-scored
  retrieval (2,725 vs 34,470). The DEV-R7 repeat attacker is BLOCKED in
  phase 2 with the memory hit as the lead signal.
- Tests: **18/18 pass** (`python3 -m unittest discover -s tests`).
- Git: local repo initialized, commit `9aa50cb`, remote `origin` set to
  https://github.com/Yvally/contextcon-fraud-agents.git (the existing
  GitHub repo, initial commit 0bc5fe2 confirmed reachable over HTTPS).
- **Push NOT done — no working git authentication on this machine:**
  `gh` is not logged in, and the local SSH key is not authorized on the
  Yvally account (GitHub SSH over port 443 answers "Permission denied
  (publickey)"; port 22 is blocked outright). To publish: from a machine
  with GitHub access, `cd` into this folder and run
  `git push -u origin main` — note the remote `main` currently holds only
  the initial README commit, while local history starts fresh, so the
  first push will need `--force-with-lease` or a fetch/rebase to merge
  the two README starts. Decide at push time; nothing else blocks it.
- Remaining before Jan 17, 2027: live run against a real Meko Cloud
  datapack (needs MEKO_API_KEY from Yanny's Meko account), the <5 min
  demo video, and the HackerEarth submission itself.

## 2026-12-02 — LIVE run against the real Meko Cloud (evening session)

The repo was published to GitHub by Yanny earlier today (push from his
PC, final commit `9a5bd8d`). This session ran the "Remember the Attacker"
validation against his real Meko Cloud account through the registered
`custom.meko` connector (API key in the vault, surrogate-only access,
MCP client at `~/workspace/custom-connectors/custom.meko/bin/client.py`).

- **Connector verification:** first real call (`list-tools` against
  https://mcp.mekodata.ai/mcp) succeeded on the first attempt, no
  401/403. The server exposes **57 tools** (memory, conversations,
  datapacks, knowledge base, artifacts, projects, AMP clusters,
  self-learning). Only the 10 tools this validation needed were
  allowlisted in the client.
- **Datapack:** `meko_default_datapack`,
  id `cb5ba8a5-4d8f-4be3-ac8f-59894a93cd77`, grant `owner`.
- **Phase 1 (write + confirm + promote), conversation
  `cc230e012d1e4ba9a01156e3a502b59c`:** the three attacker entities of
  the confirmed card-testing case CASE-0076 (ACC-104, TXN-0071) were
  written with `memory_add`, exactly as `feedback.py` defines them:
  `entity:device:DEV-R7` (id `bb624af1-e5c4-4b26-bf15-66a818eba3f5`),
  `entity:ip:198.51.100.23` (id `2680fb77-92ba-48ec-8da7-e8a56c77dccc`),
  `entity:card:CARD-104` (id `dfe8f4a2-2e12-416f-9aa8-12882c027538`,
  promoted because in card testing the card itself is the weapon).
  The analyst closure was logged with `conversation_add_message`
  (message `98095433eb17bfca3c425850ce6129c1`), then `memory_promote`
  moved all three into the shared promoted collection
  (inserted_ids = all three, none missing). `memory_get_all
  promoted=true` confirms them, stamped "promoted by Yann Kevin Ngueha".
- **Phase 2 (the catch), new conversation
  `4d919af598e6486ca05f248d8eb12a29`:** retrieval of the promoted memory
  from a fresh conversation, three ways:
  - `knowledgebase_search` — the promoted DEV-R7 entity memory is the
    **#1 hit (rerank_score 0.99997, hybrid match)**, the IP memory #2
    and the card memory #3. This is the live memory hit.
  - `context_search` — hit in the memory bucket (score 0.72) and
    returned native token accounting: **200 tokens sent of 3,000 total,
    2,800 saved (93.3%)**, the same economics the local demo reports.
  - `memory_search` — first call returned 0 hits (see gaps below), a
    re-run hit the case memory at score 0.72.
- **Decision trace:** the phase-2 BLOCK verdict for CASE-0083 /
  TXN-0084 (risk 100, block_rule, memory hit as lead evidence) was
  logged with `conversation_add_message` (message
  `4619affe0da4f88e2b441f5db17ed39c`, reasoning + structured metadata)
  and verified by reading the conversation back with
  `conversation_get` (message_count 1, full trace present).

### Gaps found vs the adapter's assumed surface (see docs/ARCHITECTURE.md)

- `datapack_list` with no arguments returns a `conversation_id_required`
  error payload: in practice a conversation must be created first.
- `memory_add` takes `{text, conversation_id}`, not `{content, scope}`;
  there is no scope parameter. Memories start private in the mem0 store.
- `memory_promote` takes `{conversation_id, memory_ids[]}`, not a key,
  and is one-way: it moves memories into the tenant knowledge base +
  promoted collection and **evicts them from mem0**, so after promotion
  `memory_search` no longer returns the entity memories. Shared-memory
  retrieval must go through `knowledgebase_search` / `context_search`
  (or `memory_get_all promoted=true`). The in-repo `MekoContextStore`
  still speaks the assumed surface; aligning its `search_memory` to
  query the knowledge base for shared scope is the follow-up code task.
- `conversation_add_message` takes `{input, output, reasoning,
  metadata}`, not `{author, content}`. Conversation writes are also
  extracted into mem0 memories asynchronously (observed lag of roughly
  15-20 s), which is why the first `memory_search` came back empty.
- No dedicated decision-trace tool exists; traces map to
  `conversation_add_message` reasoning + metadata. `artifact_put` /
  `artifact_get` exist for case files but were not exercised in this
  run (the adapter keeps artifacts local for now).

### Remaining after this session

- Demo video (< 5 min) and the HackerEarth submission before
  Jan 17, 2027, 11:59 PM PT.
- This session's doc updates are committed locally; the next GitHub
  push is Yanny's to run from his PC (no git auth on this machine).

## 2026-12-02 — Adapter aligned to the live Meko surface (code session)

`MekoContextStore` in `src/fraudsoc/context_layer.py` now speaks the
real MCP surface verified in the live run above:

- A conversation is created before any other call (session
  conversation, plus one per case); `datapack_list` is always sent
  with its `conversation_id`, and an error payload inside a successful
  result (the `conversation_id_required` trap) is treated as a failure.
- `memory_add` sends `{text, conversation_id, agent_id, metadata}` —
  plain text with the entity kind/value/verdict verbatim, structured
  fields in `metadata`; the returned mem0 id is cached, and
  `memory_promote` sends `{conversation_id, memory_ids[]}` (looking
  the id up via `memory_get_all` when this process never saw the add).
- `search_memory` queries `knowledgebase_search` for the shared scope
  (promoted memories live there, evicted from mem0) and `memory_search`
  for the private scope only; hit values are rebuilt from the hit
  metadata so the MemoryAgent's entity/verdict check works unchanged.
- `conversation_add_message` sends interaction pairs
  `{input: author, output: text, metadata}`; `add_trace` logs the
  decision trace into the case conversation (`reasoning` = rationale,
  `metadata` = the full trace). The transport now performs the MCP
  initialize handshake and tolerates SSE framing.
- Local mirror behaviour unchanged; every remote failure still falls
  back to it and is recorded in `fallback_events`.

Tests: 11 new unit tests in `tests/test_meko_adapter.py` run the
adapter against a stateful fake MCP transport (no network) covering
the call mapping, the promotion eviction, the KB retrieval path, the
trace mapping, an end-to-end MemoryAgent catch, and the wire-down
fallback. Suite: **29/29 pass** (18 pre-existing + 11 new). Local demo
unchanged: 84 transactions, precision 100%, 99.9% of fraud value
caught, 93% analyst time saved, 92% context tokens saved.
