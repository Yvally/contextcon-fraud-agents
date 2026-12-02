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
