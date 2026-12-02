# FraudSOC — fraud detection run like a security operations centre

**ContextCon 2027 · Theme 03: Agentic Fraud Detection — "Remember the Attacker"**

> Fraud teams don't lose to clever attackers. They lose to their own alert
> queue — and to attackers they already caught once, coming back through a
> door nobody remembered to watch.

FraudSOC is a multi-agent fraud detection system built by a working SOC
analyst, and it imports the three disciplines that keep a security
operations centre alive:

1. **Triage first.** Every transaction is dispositioned — auto-clear,
   monitor, escalate, block — and only *corroborated* stories ever reach a
   human.
2. **False-positive economics.** Every disposition is priced in analyst
   minutes, and the system reports what it spent. A detector that pages a
   human on one weak signal gets muted within a month; a muted detector
   detects nothing.
3. **Shared attacker memory.** When an analyst confirms a case, the
   attacker's infrastructure is promoted into shared context. The next
   attempt — different account, clean IP, days later — is caught at the
   door, because the team *remembered*.

## Run the demo (one command)

```bash
python3 run_demo.py
```

No dependencies — Python 3.10+ standard library only. The demo runs a full
SOC shift over a synthetic dataset (84 transactions, 4 planted campaigns),
including the analyst feedback loop, and prints the triage board, the
scoreboard, and one complete case file with its decision trace.

**What you will see**

| Metric (demo run, synthetic ground truth) | Result |
|---|---|
| Escalations / blocks | 5 — all fraud |
| Precision on escalations | **100%** (0 false positives) |
| Fraud value escalated or blocked | **99.9%** of $14,111 attempted |
| Analyst time vs. review-everything | **93% saved** (150 min vs 2,100) |
| Context tokens vs. full-datapack stuffing | **92% saved** by relevance-scored retrieval |

The campaigns: an account-takeover ring reusing one device across three
accounts; a card-testing run whose device (**DEV-R7**) is confirmed,
promoted to shared memory, and then caught returning on a *different*
account from a *clean domestic IP* in phase 2; plus two benign lookalikes —
a traveller in France and a salary-day spending spike — that loud
single-signal detectors would have paged a human for, and FraudSOC
correctly did not.

## Why this wins — mapped to the judging criteria

**Use of Meko (30%).** All six parts of the context are load-bearing, not
decorative: *conversations* carry each case thread (agents post findings
where the next agent reads them), *memory* holds attacker entities
(private → promoted to shared), *knowledge* holds the fraud playbooks the
investigator cites, *artifacts* hold versioned case files, *decision
traces* record every verdict with its reasoning and token cost, and
*learning* is the analyst feedback loop that promotes confirmed attackers.
See the mapping table in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

**Impact (25%).** False positives are the fraud industry's tax: industry
queues run 90%+ false-positive rates, and every false alert costs analyst
time while real fraud waits. FraudSOC's conjunctive rule and FP pricing
attack exactly that, and the demo *measures* it.

**Technical execution (20%).** Clean, stdlib-only Python; 18 unit and
end-to-end tests assert the demo's story (if the traveller ever escalates,
the build is red); one-command demo; deterministic dataset.

**Innovation (15%).** Two ideas we have not seen in fraud tooling:
the **conjunctive escalation rule** (independent signal families must
corroborate before a human is paged) and the **promotion policy** (attacker
infrastructure is always promoted to shared memory, but a victim's card in
an account takeover is *not* — promoting it would flag the customer's own
next purchase; the card is only promoted when the card itself is the
weapon, e.g. card testing).

**Presentation (10%).** This README, [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md),
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and a demo scripted to tell
its story in under five minutes of terminal output.

## Architecture

```
                 ┌────────────────────────────────────────────┐
                 │        SHARED CONTEXT (Meko-shaped)        │
                 │  conversations · memory · knowledge        │
                 │  artifacts · decision traces · learning    │
                 └────────────────────────────────────────────┘
                    ▲        ▲         ▲         ▲        ▲
   transaction ──► Memory  Velocity  Device/IP  Link    Investigator
                    agent    agent     agent    analysis  (case files)
                    │        └────┬────┴─────────┘        ▲
                    │             ▼                       │
                    │        RISK ENGINE ── verdict ──────┘
                    │   conjunctive rule + FP pricing   (on escalate)
                    ▼
              ANALYST FEEDBACK ── confirms a case ──► promotes attacker
              entities to shared memory ──► Memory agent catches the
              return. That loop is the product.
```

Agents never decide alone. Specialists emit **signals** (family, points,
confidence, plain-language evidence). The risk engine decides. The
investigator explains. The analyst teaches. Full detail in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Using the real Meko engine

The context layer ships in two forms behind one interface:

- `LocalContextStore` — SQLite implementation with the same relational
  shape as Meko's Postgres core. Runs the demo anywhere, offline.
- `MekoContextStore` — adapter for the real Meko MCP endpoint
  (`https://mcp.mekodata.ai/mcp`). Set one environment variable and the
  shared context (memory, conversations, promotions) flows through Meko:

```bash
MEKO_API_KEY=mko_tkn_... python3 run_demo.py
```

If Meko is unreachable the adapter falls back to the local mirror and logs
that it did — a fraud pipeline must never go blind silently.

**Live-validated on Dec 2, 2026** against the real Meko Cloud
(`meko_default_datapack`): the confirmed card-testing case's entities
(device DEV-R7, its IP, its card) were written, promoted to shared
memory, and retrieved from a brand-new conversation — the promoted
DEV-R7 memory came back as the #1 knowledge-base hit (rerank 0.99997),
and Meko's own `context_search` reported 200 tokens sent of 3,000
(93.3% saved). One surface lesson from the live run: promotion moves
memories out of the mem0 store into the knowledge base, so shared-memory
retrieval goes through `knowledgebase_search` / `context_search`, not
`memory_search`. Full evidence and the adapter gap list are in
[BUILD-LOG.md](BUILD-LOG.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tests

```bash
python3 -m unittest discover -s tests
```

18 tests: the conjunctive rule, each specialist agent, shared-memory
promotion and relevance metrics, and the full end-to-end scenario
(ATO ring escalates, money shot caught, traveller and salary spike *not*
escalated, repeat attacker caught by memory, every escalation has a trace
and a case file).

## Project layout

```
run_demo.py                  one-command demo
src/fraudsoc/
  models.py                  Transaction, Signal, Verdict, CaseFile, DecisionTrace
  context_layer.py           ContextStore interface, local store, Meko MCP adapter
  agents/                    memory, velocity, device_ip, graph (link), investigator
  scoring.py                 risk engine: conjunctive rule + FP economics
  orchestrator.py            the pipeline (a SOC shift in code)
  feedback.py                analyst feedback -> learning loop
  data.py                    synthetic dataset + playbooks (seeded, deterministic)
tests/                       unittest suite
docs/REQUIREMENTS.md         official ContextCon requirements (researched)
docs/ARCHITECTURE.md         deep dive
```

## Status & roadmap to Jan 17, 2027

- [x] Core system, demo, tests — done (Dec 2026)
- [x] Live run against a real Meko Cloud datapack — done Dec 2, 2026
  (write, promote, retrieve, decision trace; see BUILD-LOG.md)
- [ ] Align the in-repo Meko adapter with the verified live tool surface
- [ ] Demo video (< 5 min) walking the phase-2 catch
- [ ] HackerEarth submission with repo + video links

Built by Yann Kevin Ngueha — information security (SOC) analyst, MSc
Cybersecurity. The doctrine in this repo is the doctrine of his day job:
an alert that doesn't deserve an analyst's time is worse than no alert,
because it spends the attention the real one needed.
