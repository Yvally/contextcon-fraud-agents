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
