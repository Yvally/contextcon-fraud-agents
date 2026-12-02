# ContextCon — Official requirements (researched 2026-12-02)

Source: official HackerEarth page "ContextCon: Remember Everything" presented by
YugabyteDB — https://www.hackerearth.com/lp/challenges/contextcon
(cross-checked with eventnews.in and hack123 listings the same day).

## The event

- **ContextCon: Remember Everything**, presented by **YugabyteDB**, hosted on HackerEarth.
- Fully virtual, worldwide, 18+, free. Solo or teams of 1–4.
- Every project must use **Meko** (YugabyteDB's context engine) as its context layer.
  Any model and any MCP client can be paired with it.
- Registration opened Nov 7, 2026. **Submissions due Jan 17, 2027, 11:59 PM PT.**
- Judging Jan 18–24, 2027 by Yugabyte experts. Finalists demo live on a Final Demo Day (TBD).
  Winners announced Feb 2027.

## Prizes ($10,000 pool)

| Award | Amount |
|---|---|
| Grand prize (best overall build) | $4,000 |
| Runner-up | $2,500 |
| Second runner-up | $1,500 |
| Best use of shared memory | $1,000 |
| People's choice | $1,000 |

Grand prize framing: "The project that best shows collective memory in action:
agents that learn, share and improve over time." Best-use-of-shared-memory framing:
"Agents that build on each other's learning, with a clear decision-trace story."

## Our theme — 03 Agentic fraud detection: "Remember the Attacker"

> Account takeover leaves a trail. Make sure your agents share it.
> - Share signals
> - Connect the dots
> - Remember past attacks
> - Explain every decision

## Judging criteria (published weights)

| Criterion | Weight | What they look for |
|---|---|---|
| **Use of Meko** | **30%** | Using ALL parts of the context: conversations, memory, learning, knowledge, artifacts, and decision tracing. Blending data infrastructure, Postgres inside the context. Sharing context and collaboration to improve it. |
| **Impact & usefulness** | **25%** | A real problem, solved for real users. |
| **Technical execution** | **20%** | Working demo, code quality and architecture. |
| **Innovation** | **15%** | A fresh take on multi-agent memory and shared context. |
| **Presentation** | **10%** | Clear demo video and documentation. |

## Submission checklist

1. **Recorded demo** — link to a video walkthrough, **under 5 minutes**.
2. **GitHub repository** — public or open-source code with setup instructions.
3. **Documentation (optional)** — architecture, how you use Meko, and any token or
   relevance metrics you measured.

## What Meko is (facts that shape our architecture)

- One governed context per project ("datapack"), shared by every agent and human.
- Six context parts: **conversations** (verbatim, auto-tiered), **memory**
  (private → shared, promotable), **knowledge** (hybrid search), **decision traces**
  (reasoning + tokens), **artifacts** (versioned outputs), and **learning**
  (context improves over time from use and feedback).
- Exposed over a single MCP endpoint (`https://mcp.mekodata.ai/mcp`, bearer API key)
  plus a REST API; backed by YugabyteDB (Postgres). Published effect: relevance-scored
  retrieval sends only the relevant slice (~93% fewer tokens than stuffing a full
  datapack into the prompt; ~45% fewer LLM calls through context reuse).

## Design consequences for this project

1. The context layer is a first-class component, not a database afterthought:
   our `ContextStore` mirrors Meko's six parts one-to-one, with a local
   SQLite/Postgres-shaped implementation for offline demos and a Meko MCP
   adapter that activates when `MEKO_API_KEY` is set.
2. The demo must visibly show **collective memory**: an attacker caught the
   second time *because* the first case was remembered and shared.
3. Every verdict carries a **decision trace** (signals, rule fired, rationale,
   token cost) — that is both a judging criterion (30%) and the special
   "shared memory" award's stated story.
4. We measure and report **context metrics** (tokens sent with relevance-scored
   retrieval vs. naive full-context) in the demo output and docs.
