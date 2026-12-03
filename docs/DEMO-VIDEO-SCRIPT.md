# Demo video script — FraudSOC (ContextCon, Theme 03)

Version 4 (Dec 3, 2026): simple English on purpose, and now human and
interactive. Short sentences, easy words, one idea per line. You talk TO
the viewers: "look here", "you can see", "right?". Read it exactly as
written, slowly, it fits in about 4 min 30 s of the 5 min limit.
One terminal, one take if possible. Screen recording + voice only,
no facecam (the rules ask for a clear video walkthrough, nothing more).

Record the terminal at a large font (18 pt+), run `python run_demo.py`,
and scroll in sync with the cues.

---

## 0:00 – 0:30 — The problem

**Screen:** Terminal clean, prompt visible, nothing else. Mouse parked
bottom right. Touch nothing.

**Say:**
"Let me tell you the real problem in fraud teams.
It is not that the attackers are too smart.
The alerts never stop. And the same attacker comes back, again and again, and nobody remembers him.
My name is Yann Kevin. I work in a SOC, a security operations centre.
I built FraudSOC for these two problems. Let me show you."

## The demo launch

Click in the terminal, type `python run_demo.py`, press Enter.
The demo prints everything in a few seconds. Say nothing while it
prints. When it stops, scroll to the very top until the line
"FraudSOC — a fraud queue run like a SOC" is at the top of the screen.

## 0:30 – 1:05 — Three simple ideas

**Screen:** The header "FraudSOC — a fraud queue run like a SOC" and the
start of the PHASE 1 block visible.

**Say:**
"FraudSOC is built on three simple ideas.
One: triage first. Every transaction gets a decision, and only the strong cases come to you, the human.
Two: look at the cost. Every false alert eats your time, so the system counts analyst minutes, like money.
Three: remember the attacker. When you confirm a fraud, we save his device and his IP in a shared memory, in Meko.
So the next time he shows up, we catch him at the door."

## 1:05 – 2:00 — Phase 1

**Screen:** Scroll down 2 or 3 notches. The 4 ESCALATE and BLOCK lines
and the small "Triage board after phase 1" table centred on screen.

**Say:**
"Now watch this. Phase one: seventy-eight transactions come in.
Seventy-two are cleared automatically. Two are watched. Only four come to a human.
Look here: an account takeover ring, one device on three accounts. And here, a card testing attack.
But look at these two. A man travelling in France. A man spending big on payday. They look bad, right?
A normal tool sends you alerts for them. FraudSOC does not.
Why? Because one weak signal is never enough. You need two different signals that agree. That is the rule."

## 2:00 – 2:40 — The analyst teaches the system

**Screen:** Scroll to the "ANALYST FEEDBACK" block, centred.

**Say:**
"Now you, the analyst, check the four cases. All four are real fraud.
So we save their devices, IPs and cards in the shared memory.
But wait, there is one exception, and it matters.
In an account takeover, the card belongs to the victim. It is her card, not the attacker's.
We never save the victim's card. If we do, we block the real client later. Nobody wants that.
We save the card only when the card is the weapon, like in card testing.
You teach the system. The system remembers."

## 2:40 – 3:40 — Phase 2, the catch

**Screen:** Scroll to the "PHASE 2 — 6 transactions" line at the top for
the start. From "But look at the device", keep scrolling slowly down to
the "THE CATCH — full case file for the returning attacker" block, then
scroll very slowly through the case file while reading. At the end of
the section, the bottom of the file ("Decision trace") must be visible.

**Say:**
"Phase two. Three days later, look at this one.
One transaction, one thousand eight hundred dollars. A new account. A clean IP. You see nothing dangerous, right?
But look at the device: DEV-R7. The same device from the card testing case.
Yes, he came back. They always come back.
The memory agent sees it, and four signals agree: the amount, the device, the links, and the memory.
The decision is BLOCK, risk one hundred.
And look at this case file. Everything is in simple words: the reasons, the playbooks, what you do next.
It even tells you what could change the decision. And every step is there, like an audit."

## 3:40 – 4:20 — The results

**Screen:** Scroll back up to the "SCOREBOARD" block, full screen.

**Say:**
"So, what do we get? Look at the scoreboard.
Eighty-four transactions. Five cases come to a human. Five are fraud. Zero false alerts.
We catch ninety-nine point nine percent of the fraud money.
We save ninety-three percent of your time.
And we send ninety-two percent fewer tokens to the context.
And it is not only local. On December second, we ran the same test on the real Meko Cloud.
We saved the attacker's device, we promoted it, and from a new conversation, the system found it first. Number one.
Meko sent only two hundred tokens out of three thousand. You can check it in the repo."

## 4:20 – 4:30 — The close

**Screen:** Scroll to the very bottom. The line "Demo complete." must
be visible.

**Say:**
"So that is FraudSOC.
A bad alert is worse than no alert, because it steals the time you need for the real one.
The code, the tests, everything is in the repo, right there. Go and try it yourself.
Thank you for watching."

---

## Recording notes

- Read slowly, one line at a time. The pauses are built into the timing.
- Terminal font large, window ~120 columns so the case file doesn't wrap.
- The demo is deterministic: every take prints identical numbers.
- If a take fails (a word sticks, a pop-up, the phone rings): stop the
  capture, delete the video, start again from the top. Never cut the
  victim's card exception (2:00–2:40) or the catch (2:40–3:40).
- Total narration ≈ 500 words of simple English ≈ 4 min 30 s at a slow
  reading pace, leaving ~30 s of margin under the 5 min cap.
- Phone-readable copy with the full recording checklist:
  `docs/script-video-v4.html`.
