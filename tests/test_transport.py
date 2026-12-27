"""Transport som enkelt månadsbelopp. Alla konton och belopp är påhittade."""

import unittest

from app import calc, db
from tests.helpers import ServerMixin, kr

LON = kr(26000)
SKATT = kr(450)
SKATT_IN = kr(3200)


class TransportBase(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.tax = db.reserve_id(self.conn, "tax")
        self.transport = db.reserve_id(self.conn, "transport")

    def call(self, path, verb="POST", **body):
        status, data, _ = self.c.req(verb, "/api/" + path, body or None)
        self.assertEqual(status, 200, data)
        return data

    def month(self, m):
        return self.call(f"month/2033/{m}", "GET")

    def item(self, m, kind, label, budget, **kw):
        return self.call(
            "items", year=2033, month=m, kind=kind, label=label, budget=budget, **kw
        )

    def allocate(self, m, account, amount):
        return self.call(
            f"month/2033/{m}/allocation", account_id=account, amount=amount
        )

    def transports(self, m):
        return [
            i
            for i in calc.load_month(self.conn, 2033, m)[1]
            if i["kind"] == "reserve_alloc" and i["account_id"] == self.transport
        ]


class Disposable(TransportBase):
    """Kostnaden tas antingen som räkning eller som Transport, aldrig dubbelt."""

    def setUp(self):
        super().setUp()
        self.call("accounts?year=2033", "GET")
        self.call(
            f"accounts/{self.tax}",
            "PATCH",
            opening=SKATT_IN,
            opening_year=2033,
            opening_month=1,
        )
        self.item(1, "net_salary", "Lön", LON)
        self.allocate(1, self.tax, SKATT)

    def check(self, data, bills, transport):
        expected = LON - SKATT - bills - transport
        summary = data["summary"]
        self.assertEqual(summary["bills_total"], bills)
        self.assertEqual(
            summary["allocs"], {"transport": transport, "tax": SKATT, "other": 0}
        )
        self.assertEqual(summary["disposable"], expected)
        self.assertEqual(summary["formulas"]["disposable"]["result"], expected)
        # Samma svar från beräkningen direkt och i årsvyn.
        self.assertEqual(
            calc.month_summary(self.conn, 2033, 1)[2]["disposable"], expected
        )
        year = calc.year_summary(self.conn, 2033)
        self.assertEqual(year["months"][0]["disposable"], expected)
        # Den separata skattereserven har bara fått sin egen avsättning.
        self.assertEqual(year["tax_alloc"], SKATT)
        self.assertEqual(year["tax_paid"], 0)
        ledger = calc.account_ledger(self.conn, self.tax)
        self.assertEqual(ledger["balance"], SKATT_IN + SKATT)

    def test_zero_transport_and_card_bill(self):
        self.allocate(1, self.transport, 0)
        self.check(self.month(1), bills=0, transport=0)
        data = self.item(1, "bill", "Kortinbetalning", kr(1730), method="manuell")
        self.check(data, bills=kr(1730), transport=0)
        # Avprickning av räkningen ändrar inte budgeten eller skattereserven.
        data = self.call(f"items/{data['item_id']}", "PATCH", paid=True)
        self.check(data, bills=kr(1730), transport=0)
        self.assertEqual(data["summary"]["real"]["out"], kr(1730))

    def test_positive_transport_without_bill(self):
        data = self.allocate(1, self.transport, kr(1280))
        self.check(data, bills=0, transport=kr(1280))


class Complete(TransportBase):
    """Komplettering respekterar Transport som redan är ifylld, även med noll."""

    def setUp(self):
        super().setUp()
        self.item(
            1, "reserve_alloc", "Transport", kr(1640), account_id=self.transport
        )
        self.item(1, "bill", "Hyra", kr(7300))
        self.source = calc.load_month(self.conn, 2033, 1)

    def complete(self, mode):
        path = "month/2033/2/"
        src = dict(year=2033, month=1, mode=mode)
        plan = self.call(path + "preview", **src)
        self.call(path + "apply", revision=plan["revision"], **src)
        again = self.call(path + "preview", **src)
        self.assertEqual(again["rows"], [])
        self.assertEqual(calc.load_month(self.conn, 2033, 1), self.source)
        return plan

    def test_existing_amount_or_zero_is_kept(self):
        for mode in ("full", "recurring"):
            for amount in (kr(910), 0):
                with self.subTest(mode=mode, amount=amount):
                    self.conn.execute("DELETE FROM months WHERE month=2")
                    self.item(2, "bill", "El", kr(820))
                    # Direktinmatningen döper raden efter kontot.
                    self.allocate(2, self.transport, amount)
                    before = calc.load_month(self.conn, 2033, 2)[1]
                    old, new = self.transports(1)[0], self.transports(2)[0]
                    self.assertEqual(
                        (old["label"], new["label"]), ("Transport", "Transportreserv")
                    )
                    self.assertNotEqual(old["series_key"], new["series_key"])

                    plan = self.complete(mode)
                    self.assertEqual([r["label"] for r in plan["rows"]], ["Hyra"])
                    self.assertIn("Transport", plan["conflicts"])
                    self.assertEqual(self.transports(2), [new])
                    after = calc.load_month(self.conn, 2033, 2)[1]
                    self.assertEqual([i for i in after if i in before], before)
                    self.assertEqual(
                        sorted(i["label"] for i in after if i["kind"] == "bill"),
                        ["El", "Hyra"],
                    )
                    summary = self.month(2)["summary"]
                    self.assertEqual(summary["allocs"]["transport"], amount)
                    self.assertEqual(summary["bills_total"], kr(8120))
                    self.assertEqual(summary["disposable"], -kr(8120) - amount)

    def test_missing_transport_is_added(self):
        self.item(2, "bill", "El", kr(820))
        plan = self.complete("full")
        self.assertEqual(
            sorted(r["label"] for r in plan["rows"]), ["Hyra", "Transport"]
        )
        self.assertEqual([i["budget"] for i in self.transports(2)], [kr(1640)])


class Overview(TransportBase):
    def overviews(self):
        """Reservöversikt per konto. Utelämnad nyckel och null räknas lika."""
        accounts = {a["id"]: a for a in self.month(1)["accounts"]}
        return (
            accounts[self.transport].get("overview"),
            accounts[self.tax].get("overview"),
        )

    def test_ordinary_transport_has_no_overview(self):
        self.call("month/2033/1")
        for amount in (None, 0, kr(1190)):
            with self.subTest(amount=amount):
                if amount is not None:
                    self.conn.execute("DELETE FROM items")
                    self.allocate(1, self.transport, amount)
                transport, tax = self.overviews()
                self.assertIsNone(transport)
                self.assertIsNotNone(tax)
                self.assertEqual(len(tax["plan"]), 12)

    def test_transport_used_as_reserve_keeps_overview(self):
        account = f"accounts/{self.transport}"
        uses = {
            "separat konto": lambda: self.call(account, "PATCH", separate=True),
            "ingångssaldo": lambda: self.call(account, "PATCH", opening=kr(540), opening_year=2033, opening_month=1),
            "avstämning": lambda: self.call(
                account + "/check", year=2033, month=1, balance=kr(610)
            ),
            "reservbetalning": lambda: self.item(
                1, "reserve_payment", "Däck", kr(370), account_id=self.transport
            ),
        }
        for name, use in uses.items():
            with self.subTest(name):
                self.conn.execute("DELETE FROM months")
                self.conn.execute("DELETE FROM reserve_checks")
                self.conn.execute(
                    "UPDATE accounts SET separate=0,opening=NULL WHERE id=?",
                    (self.transport,),
                )
                self.call("month/2033/1")
                # Separat konto väljs innan den första avsättningen låser kontots roll.
                if name == "separat konto":
                    use()
                self.allocate(1, self.transport, kr(1190))
                if name != "separat konto":
                    use()
                transport, tax = self.overviews()
                self.assertIsNotNone(transport)
                self.assertIsNotNone(tax)


if __name__ == "__main__":
    unittest.main()
