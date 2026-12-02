"""Synthetic demonstration dataset.

Deterministic (seeded) so judges get the same run every time. Ten accounts
with honest baseline behaviour, and four planted fraud campaigns:

1. **Account-takeover ring** — one device + one anonymizer IP hitting three
   accounts in 45 minutes, amounts escalating.
2. **Card testing** — five micro-probes, then the money shot. Run from
   device DEV-R7, the campaign the analyst will confirm in phase 1...
3. **The repeat attacker** — ...because in phase 2 DEV-R7 comes back, on a
   different account, from a clean domestic IP, having learned. Only shared
   memory catches it.
4. **Benign lookalikes** — a traveller in France and a salary-day spending
   spike. Loud single-family signals, honest people. The conjunctive rule
   exists for them.

Ground truth labels live here, visible to the demo's scoreboard and the
tests — never to the agents.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from .models import Transaction

ACCOUNTS = [f"ACC-{n}" for n in range(101, 111)]
HOME = {a: {"device": f"DEV-H{a[-3:]}", "card": f"CARD-{a[-3:]}",
            "ip": f"192.0.2.{10 + i}", "country": "CA"}
        for i, a in enumerate(ACCOUNTS)}

MERCHANTS = [("Grocery Store", "grocery"), ("Coffee Shop", "food"),
             ("Transit Pass", "transport"), ("Pharmacy", "health"),
             ("Bookstore", "retail"), ("Streaming Service", "subscription"),
             ("Restaurant", "food"), ("Fuel Station", "transport")]


def _txn(txn_id, ts, account, amount, merchant, category, *,
         device=None, card=None, ip=None, ip_country="CA", channel="web"):
    h = HOME[account]
    return Transaction(
        txn_id=txn_id, ts=ts, account_id=account, amount=amount, currency="CAD",
        merchant=merchant, merchant_category=category,
        card_id=card or h["card"], device_id=device or h["device"],
        ip=ip or h["ip"], ip_country=ip_country,
        account_country="CA", channel=channel)


def build_dataset() -> tuple[list[Transaction], list[Transaction], dict[str, str]]:
    """Returns (phase1, phase2, ground_truth) with truth in {fraud, legit}."""
    rng = random.Random(42)
    truth: dict[str, str] = {}
    phase1: list[Transaction] = []
    phase2: list[Transaction] = []
    seq = [0]

    def add(bucket, txn, label):
        bucket.append(txn)
        truth[txn.txn_id] = label

    def nid() -> str:
        seq[0] += 1
        return f"TXN-{seq[0]:04d}"

    # --- honest baselines, Dec 28-29 (all before the Dec 30 attacks, so
    # every account has a real history when the campaigns start) ----------
    for account in ACCOUNTS:
        base = datetime(2026, 12, 28, 8, 0) + timedelta(hours=rng.randint(0, 10))
        for _ in range(6):
            base += timedelta(hours=rng.randint(2, 6))
            merchant, category = rng.choice(MERCHANTS)
            add(phase1, _txn(nid(), base, account,
                             round(rng.uniform(9, 185), 2), merchant, category),
                "legit")

    # ACC-101 has a fresh legit transaction the morning of the attack, so
    # the takeover trips impossible-travel honestly.
    add(phase1, _txn(nid(), datetime(2026, 12, 30, 7, 55), "ACC-101",
                     64.20, "Coffee Shop", "food"), "legit")
    # ACC-105's median is a bit higher (hotel will matter, but not convict).
    add(phase1, _txn(nid(), datetime(2026, 12, 29, 20, 10), "ACC-105",
                     240.00, "Airline", "travel"), "legit")

    # --- campaign 1: account-takeover ring, Dec 30 morning ----------------
    ring = [("ACC-101", datetime(2026, 12, 30, 9, 2), 2400.00),
            ("ACC-102", datetime(2026, 12, 30, 9, 20), 4800.00),
            ("ACC-103", datetime(2026, 12, 30, 9, 45), 3900.00)]
    for account, ts, amount in ring:
        add(phase1, _txn(nid(), ts, account, amount, "Electronics Store",
                         "electronics", device="DEV-X9", ip="203.0.113.7",
                         ip_country="RU"), "fraud")

    # --- campaign 2: card testing on ACC-104, Dec 30 afternoon ------------
    probe_time = datetime(2026, 12, 30, 14, 0)
    for i, amount in enumerate([1.20, 2.50, 1.80, 3.10, 2.20]):
        add(phase1, _txn(nid(), probe_time + timedelta(minutes=2 * i),
                         "ACC-104", amount, "App Store", "digital",
                         device="DEV-R7", ip="198.51.100.23",
                         ip_country="US"), "fraud")
    add(phase1, _txn(nid(), probe_time + timedelta(minutes=12), "ACC-104",
                     1200.00, "Gift Cards", "digital", device="DEV-R7",
                     ip="198.51.100.23", ip_country="US"), "fraud")

    # --- benign lookalike 1: the traveller (ACC-105 in France) -------------
    add(phase1, _txn(nid(), datetime(2026, 12, 30, 16, 30), "ACC-105",
                     700.00, "Hotel", "travel", ip="192.0.2.200",
                     ip_country="FR"), "legit")
    add(phase1, _txn(nid(), datetime(2026, 12, 30, 19, 5), "ACC-105",
                     85.00, "Restaurant", "food", ip="192.0.2.200",
                     ip_country="FR"), "legit")

    # --- benign lookalike 2: salary-day spike (ACC-106) ---------------------
    spike = datetime(2026, 12, 30, 12, 0)
    for i, amount in enumerate([62.0, 148.0, 89.0, 210.0, 74.0]):
        merchant, category = MERCHANTS[i % len(MERCHANTS)]
        add(phase1, _txn(nid(), spike + timedelta(minutes=3 * i), "ACC-106",
                         amount, merchant, category, channel="pos"), "legit")

    # --- phase 2, Jan 2: honest traffic continues ---------------------------
    for account in ["ACC-102", "ACC-106", "ACC-107", "ACC-109"]:
        add(phase2, _txn(nid(), datetime(2027, 1, 2, 9, 0), account,
                         round(rng.uniform(15, 140), 2), "Grocery Store",
                         "grocery"), "legit")
    add(phase2, _txn(nid(), datetime(2027, 1, 2, 11, 40), "ACC-108",
                     52.30, "Pharmacy", "health"), "legit")

    # --- campaign 3: DEV-R7 returns, on ACC-108, from a clean IP ------------
    add(phase2, _txn(nid(), datetime(2027, 1, 2, 10, 15), "ACC-108",
                     1800.00, "Crypto Exchange", "financial", device="DEV-R7",
                     ip="192.0.2.88", ip_country="CA"), "fraud")

    phase1.sort(key=lambda t: t.ts)
    phase2.sort(key=lambda t: t.ts)
    return phase1, phase2, truth


PLAYBOOKS = [
    ("pb-ato", "Playbook: Account takeover (ATO)",
     "Account takeover leaves a trail: a new device, geography that does not "
     "match the account, anonymizer or VPN exit infrastructure, and amounts "
     "that break the account's own habits. No single one of these convicts — "
     "travellers exist. Escalate when independent families corroborate, and "
     "always check whether the device or IP is shared with other accounts.",
     ["ato", "device", "ip", "anonymizer", "geo"]),
    ("pb-card-testing", "Playbook: Card testing",
     "Card testing probes a stolen card with micro-transactions under $5, "
     "then spends. The probes are cheap noise; the money shot that follows "
     "within the hour is the event. Confirm the case, promote the device "
     "and card to shared memory, and expect the same device to return on a "
     "different account within days.",
     ["card", "testing", "velocity", "micro"]),
    ("pb-rings", "Playbook: Fraud rings and infrastructure reuse",
     "Rings reuse devices, IPs and funding instruments across accounts. One "
     "shared entity is a coincidence worth a note; two or more shared entity "
     "types across accounts is a ring pattern. Map the graph before closing "
     "any single case: closing one account of a ring teaches the ring, not "
     "the team.",
     ["ring", "link", "graph", "shared", "device"]),
    ("pb-triage", "Playbook: Triage and false-positive economics",
     "Every alert costs analyst minutes. A detector that pages a human on a "
     "single weak signal will be muted within a month, and a muted detector "
     "detects nothing. Reserve escalation for corroborated stories, monitor "
     "the rest cheaply, and measure precision on escalations like a SOC "
     "measures its queue.",
     ["triage", "false", "positive", "escalation", "monitor"]),
]


def seed_knowledge(ctx) -> None:
    for doc_id, title, text, tags in PLAYBOOKS:
        ctx.put_knowledge(doc_id, title, text, tags)
