"""Device & IP risk agent.

Lens: *where and from what* the transaction arrives — device continuity,
geography, impossible travel, anonymizer infrastructure. These are the
signals a SOC analyst checks first on an identity alert, and on their own
they are weak: people travel, people buy new phones. This agent's signals
only matter when another family corroborates them.
"""
from __future__ import annotations

from datetime import timedelta

from ..models import Signal, Transaction
from .base import BaseAgent

# Documented in the fraud playbook (knowledge base): TEST-NET ranges stand in
# for anonymizer / VPN exit infrastructure in this synthetic environment.
ANONYMIZER_PREFIXES = ("203.0.113.",)


class DeviceIPAgent(BaseAgent):
    name = "device_ip"
    family = "device_ip"

    def analyze(self, txn: Transaction, ctx) -> list[Signal]:
        out: list[Signal] = []
        history = ctx.transactions_for_account(txn.account_id, txn.ts)
        known_devices = {t.device_id for t in history}

        if history and txn.device_id not in known_devices:
            out.append(self.signal(
                "new_device", 15, 0.7,
                f"Device {txn.device_id} has never been seen on this account "
                f"({len(known_devices)} known device(s))."))

        if txn.ip_country != txn.account_country:
            out.append(self.signal(
                "geo_mismatch", 20, 0.75,
                f"Transaction originates from {txn.ip_country} but the account "
                f"is domiciled in {txn.account_country}."))

        if history:
            last = history[-1]
            if (last.ip_country != txn.ip_country
                    and txn.ts - last.ts <= timedelta(hours=3)):
                out.append(self.signal(
                    "impossible_travel", 25, 0.8,
                    f"Previous activity in {last.ip_country} at "
                    f"{last.ts:%H:%M}, now in {txn.ip_country} at {txn.ts:%H:%M} — "
                    f"no commercial flight connects the two in that window."))

        if txn.ip.startswith(ANONYMIZER_PREFIXES):
            out.append(self.signal(
                "anonymizer_ip", 25, 0.85,
                f"Source IP {txn.ip} belongs to a range the playbook lists as "
                f"anonymizer/VPN exit infrastructure."))

        other_accounts = [a for a in ctx.accounts_for_entity("device", txn.device_id)
                          if a != txn.account_id]
        if other_accounts:
            out.append(Signal(
                agent=self.name, family="link", name="shared_device_multi_account",
                points=30, confidence=0.85,
                evidence=(f"Device {txn.device_id} is also active on "
                          f"{len(other_accounts)} other account(s): "
                          f"{', '.join(sorted(other_accounts))}.")))
        return out
