"""Gemensam betalstatus, snabbfält och betalningsscheman i isolerad testdatabas."""
import unittest
from unittest.mock import patch

from app import calc, db, server
from tests.helpers import ServerMixin, kr
from tests.test_calc import add


class Review(ServerMixin, unittest.TestCase):
    url = "/api/month/2032/4"

    def setUp(self):
        super().setUp()
        self.c.setup()
        db.get_or_create_month(self.conn, 2032, 4)

    def call(self, path="", method="GET", status=200, **body):
        code, result, _ = self.c.req(method, path if path.startswith("/api") else self.url + path, body or None)
        self.assertEqual(code, status, result)
        return result

    def test_manual_actual_and_payment_toggle(self):
        c = self.conn
        tax = db.reserve_id(c, "tax")
        c.execute("UPDATE accounts SET opening=?,opening_year=2032,opening_month=4,separate=1 WHERE id=?", (kr(900), tax))
        save = c.execute("INSERT INTO accounts(name,kind,opening) VALUES('Prov','savings',0)").lastrowid
        debt = c.execute("INSERT INTO debts(name,opening) VALUES('Lån',?)", (kr(700),)).lastrowid
        for kind, options in [
            ("bill", {}), ("card_sub", {}), ("reserve_payment", dict(account_id=tax)),
            ("savings_transfer", dict(account_id=save)), ("card_invoice", {}),
            ("debt_payment", dict(debt_id=debt, amort=kr(35), interest=kr(10))),
        ]:
            add(c, 2032, 4, kind, kind, kr(50), actual=kr(45), **options)
        for paid in (0, 1, 0):
            c.execute("UPDATE items SET paid=?", (paid,))
            response = self.call()
            self.assertEqual({i["payment_state"] for i in response["items"]}, {"paid" if paid else "unpaid"})
            s = response["summary"]
            self.assertEqual(s["real"]["out"], kr(270)*paid)
            self.assertEqual(s["real"]["payroll_out"], kr(225)*paid)
            self.assertEqual(s["remaining"], kr(270)*(1-paid))
            self.assertEqual(s["cashflow_remaining"]["out"], s["remaining"])
            for key, value in s["cashflow_remaining"].items():
                self.assertEqual(value+s["real"][key], s["cashflow"][key])
            self.assertEqual(calc.account_ledger(c, save)["actual_balance"], kr(45)*paid)
            self.assertEqual(calc.account_ledger(c, tax)["actual_balance"], kr(900-45*paid))
            self.assertEqual(calc.debt_ledger(c, debt)["actual_balance"], kr(700-35*paid))
            self.assertEqual(server.subscription_history(c, 2032)[0]["months"][3]["booked"], kr(45)*paid)

    def test_zero_card_and_direct_debit(self):
        add(self.conn, 2032, 4, "bill", "Noll", kr(41), actual=0)
        add(self.conn, 2032, 4, "bill", "Köp", kr(41), actual=kr(38), method="kreditkort")
        add(self.conn, 2032, 4, "autogiro", "Automatisk", kr(53), due_date="2032-04-14")
        add(self.conn, 2032, 4, "autogiro", "Känd", kr(49), actual=kr(47), due_date="2032-04-15")
        for day, expected in ((13, 47), (14, 100)):
            with patch.object(calc, "iso_today", return_value=f"2032-04-{day}"):
                s = calc.month_summary(self.conn, 2032, 4)[2]
                self.assertEqual(s["real"]["out"], kr(expected))
                self.assertEqual(s["remaining"], 0)
                self.assertEqual(s["cashflow_remaining"]["out"], kr(100-expected))

    def test_undo_shortcuts(self):
        for purpose in ("transport", "tax"):
            aid = db.reserve_id(self.conn, purpose)
            result = self.call("/allocation", "POST", account_id=aid, amount=kr(42))
            row, = result["items"]
            edit = self.call("/allocation", "POST", account_id=aid, amount=kr(85),
                             item_id=row["id"], before=row["budget"], revision=row["revision"])
            self.assertEqual(edit["last_change"]["budget"], [kr(85), kr(42)])
            restored = self.call("/undo-change", "POST", token=edit["last_change"]["token"])
            self.assertEqual(restored["items"][0]["budget"], kr(42))
            removed = self.call("/undo-change", "POST", token=restored["last_change"]["token"])
            self.assertEqual(removed["items"], [])

    def test_schedule_due_collision_and_rollback(self):
        body = dict(name="Testår", cycle="year", amount=kr(55), start_date="2031-04-01",
                    include_period=dict(year=2032, month=4))
        def create(status=200, **other):
            return self.call("/api/subscriptions", "POST", status, **{**body, **other})
        create(409, include_period=dict(year=2032, month=7))
        create(400, include_period="fel")
        self.assertFalse(self.call("/api/subscriptions")["subscriptions"])
        self.assertEqual(create()["included_count"], 1)
        self.assertEqual(create(name="Vinter", start_date="2031-12-01")["included_count"], 0)
        self.assertEqual(self.call("/sync-subs", "POST")["result"]["added"], 0)
        add(self.conn, 2032, 4, "bill", "Kollision", kr(71))
        self.assertEqual(create(name="kollision")["included_count"], 0)
        self.assertEqual(sorted(i["budget"] for i in self.call()["items"]), [kr(55), kr(71)])

    def test_calculator_fields(self):
        with self.assertRaisesRegex(ValueError, "månadsbelopp"):
            calc.calc_preview("underhall", {"persons": [{"monthly": "abc"}]})
        with self.assertRaisesRegex(ValueError, "antal månader"):
            calc.calc_preview("fri", {"rows": [{"per_months": "abc"}]})
