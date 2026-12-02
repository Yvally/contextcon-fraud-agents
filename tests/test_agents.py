import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fraudsoc import LocalContextStore                    # noqa: E402
from fraudsoc.agents import DeviceIPAgent, VelocityAgent  # noqa: E402
from fraudsoc.models import Transaction                   # noqa: E402


def make_txn(txn_id, ts, account="ACC-1", amount=50.0, device="DEV-1",
             ip="192.0.2.1", ip_country="CA"):
    return Transaction(txn_id=txn_id, ts=ts, account_id=account, amount=amount,
                       currency="CAD", merchant="Shop", merchant_category="retail",
                       card_id="CARD-1", device_id=device, ip=ip,
                       ip_country=ip_country, account_country="CA")


class TestVelocityAgent(unittest.TestCase):
    def test_burst_detected(self):
        ctx = LocalContextStore()
        t0 = datetime(2026, 12, 30, 10, 0)
        for i in range(4):
            ctx.record_transaction(make_txn(f"T{i}", t0 + timedelta(minutes=i)))
        signals = VelocityAgent().analyze(
            make_txn("T4", t0 + timedelta(minutes=4)), ctx)
        self.assertIn("burst_velocity", [s.name for s in signals])

    def test_card_testing_detected(self):
        ctx = LocalContextStore()
        t0 = datetime(2026, 12, 30, 10, 0)
        for i, amt in enumerate([1.0, 2.0, 1.5, 3.0]):
            ctx.record_transaction(make_txn(f"P{i}", t0 + timedelta(minutes=2 * i),
                                            amount=amt))
        signals = VelocityAgent().analyze(
            make_txn("BIG", t0 + timedelta(minutes=10), amount=900.0), ctx)
        self.assertIn("card_testing_pattern", [s.name for s in signals])


class TestDeviceIPAgent(unittest.TestCase):
    def test_geo_and_new_device(self):
        ctx = LocalContextStore()
        t0 = datetime(2026, 12, 30, 10, 0)
        ctx.record_transaction(make_txn("H1", t0))
        signals = DeviceIPAgent().analyze(
            make_txn("H2", t0 + timedelta(hours=5), device="DEV-NEW",
                     ip="203.0.113.9", ip_country="RU"), ctx)
        names = [s.name for s in signals]
        self.assertIn("new_device", names)
        self.assertIn("geo_mismatch", names)
        self.assertIn("anonymizer_ip", names)


if __name__ == "__main__":
    unittest.main()
