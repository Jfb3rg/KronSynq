"""Automatiska betalningar och sparkonton med enbart fiktiva uppgifter."""
import datetime
import unittest
from unittest.mock import patch

from app import calc, db, notify, planning, server, xlsx_import
from tests.helpers import ServerMixin, TempDataMixin, kr
from tests.test_calc import add
from tests.test_import import load


class DirectDebit(TempDataMixin, unittest.TestCase):
    @patch("app.calc.iso_today", return_value="2031-12-10")
    def test_existing_import_and_undo(self, _today):
        c = self.conn
        preview = xlsx_import.analyze(load(), 2031, None, "prov.xlsx", c)
        with db.tx(c):
            batch, _ = xlsx_import.commit(c, preview)
        before = list(c.execute("SELECT * FROM items ORDER BY id"))
        month = server.month_payload(c, 2031, 12)
        automatic = [i for i in month["items"] if i["debit_status"] == "automatic"]
        self.assertEqual(len(automatic), 4)
        self.assertTrue(all(not i["paid"] and i["actual"] is None for i in automatic))
        self.assertEqual(month["summary"]["auto_total"], kr(2400))
        self.assertEqual(month["summary"]["savings_actual"], kr(2000))
        self.assertEqual(calc.year_summary(c, 2031)["totals"]["savings_actual"], kr(24000))
        self.assertEqual(list(c.execute("SELECT * FROM items ORDER BY id")), before)
        with db.tx(c):
            xlsx_import.undo(c, batch)
        self.assertFalse(c.execute("SELECT 1 FROM items").fetchone())

    @patch("app.calc.iso_today", return_value="2031-12-10")
    def test_subscription_payment_choices_and_copy(self, _today):
        c = self.conn
        for label, method, amount in [("Film", "", 54), ("Tidning", "autogiro", 37),
                                      ("Böcker", "kreditkort", 43), ("Musik", "manuell", 19)]:
            add(c, 2031, 12, "card_sub", label, kr(amount), method=method, recurring=1,
                due_date="2031-12-12", paid=int(label == "Musik"))
        add(c, 2031, 12, "bill", "Tom rad", 0, due_date="2031-12-12")
        add(c, 2031, 12, "card_sub", "Inget drogs", kr(71), actual=0, due_date="2031-12-12")
        add(c, 2031, 12, "card_sub", "Paus", 0)
        data = server.month_payload(c, 2031, 12)
        s = data["summary"]
        self.assertEqual((s["remaining"], s["unpaid_count"], s["auto_pending"]), (kr(54), 1, kr(37)))
        self.assertEqual(s["bills_total"], kr(153))
        self.assertEqual([r["label"] for r in s["formulas"]["remaining"]["terms"]], ["Film"])
        self.assertEqual({i["label"]: i["payment_state"] for i in data["items"] if i["payment_state"]},
                         {"Film":"unpaid", "Tidning":"pending", "Musik":"paid"})
        messages = notify.upcoming(c, datetime.date(2031, 12, 10))
        self.assertEqual(len(messages), 1)
        self.assertIn("Film", messages[0]["text"])
        add(c, 2031, 12, "card_invoice", "Kortfaktura", kr(43))
        s = server.month_payload(c, 2031, 12)["summary"]
        self.assertEqual((s["remaining"], s["unpaid_count"]), (kr(97), 2))
        self.assertEqual((s["bills_total"], s["cashflow"]["out"]), (kr(153), kr(153)))
        with patch("app.calc.iso_today", return_value="2031-12-12"):
            after = server.month_payload(c, 2031, 12)["summary"]
            self.assertEqual((after["remaining"], after["auto_pending"], after["paid_total"]),
                             (kr(97), 0, kr(56)))
        planning.apply(c, planning.preview(c, (2031, 12), (2032, 1)))
        future = {i["label"]: i for i in server.month_payload(c, 2032, 1)["items"]}
        self.assertEqual(future["Tidning"]["due_date"], "2032-01-12")
        self.assertEqual(future["Tidning"]["payment_state"], "pending")
        self.assertTrue(future["Böcker"]["credit_purchase"])
        self.assertEqual(future["Musik"]["payment_state"], "unpaid")
        self.assertEqual(server.month_payload(c, 2031, 12)["summary"]["remaining"], kr(97))

    def test_explicit_paid_and_later_due_date(self):
        item = dict(kind="autogiro", method="autogiro", actual=None, paid=1, due_date="2032-02-11", budget=kr(54))
        period = dict(year=2032, month=2)
        self.assertEqual(calc.debit_status(item, period, "2032-02-01"), "recorded")
        self.assertEqual(calc.debit_status(dict(item, paid=0), period, "2032-02-01"), "pending")

    def test_cutoff_and_explicit_outcomes(self):
        c = self.conn
        add(c, 2031, 12, "autogiro", "Larm", kr(82))
        add(c, 2031, 12, "savings_transfer", "Resor", kr(21), method="autogiro", due_date="2031-12-14")
        add(c, 2031, 12, "savings_transfer", "Paus", kr(43), method="autogiro", actual=0)
        add(c, 2031, 12, "savings_transfer", "Ändrad", kr(12), method="autogiro", actual=kr(19))
        add(c, 2031, 12, "bill", "Avgift", kr(27), method="autogiro", paid=1)
        add(c, 2031, 12, "autogiro", "Manuell", kr(7), method="manuell")
        add(c, 2031, 12, "autogiro", "Kort", kr(13), method="kreditkort")
        add(c, 2031, 12, "autogiro", "Tom", 0)
        add(c, 2032, 1, "savings_transfer", "Resor", kr(21), method="autogiro", due_date="2031-12-14")
        with patch("app.calc.iso_today", return_value="2031-12-13"):
            before = server.month_payload(c, 2031, 12)
            self.assertEqual(before["summary"]["auto_pending"], kr(21))
            self.assertEqual(before["summary"]["remaining"], kr(7))
            self.assertEqual(before["summary"]["unpaid_count"], 1)
            self.assertEqual(before["summary"]["real"]["out"], kr(128))
            self.assertFalse(notify.upcoming(c, datetime.date(2031, 12, 13)))
        with patch("app.calc.iso_today", return_value="2031-12-14"):
            data = server.month_payload(c, 2031, 12)
            sm = data["summary"]
            self.assertEqual(before["status_revision"], data["status_revision"])
            self.assertEqual(sm["real"]["out"], kr(149))
            self.assertEqual(sm["paid_total"], kr(149))
            self.assertEqual(sm["real"]["payroll_out"], kr(149))
            self.assertEqual(sm["savings_actual"], kr(40))
            self.assertEqual(sm["savings_budget"], kr(76))
            self.assertEqual(sm["bills_total"], kr(169))
            self.assertEqual(sum(map(calc.eff, calc.drill(c, 2031, "savings_actual"))), kr(40))
            self.assertEqual(calc.month_summary(c, 2032, 1)[2]["savings_actual"], 0)

    @patch("app.calc.iso_today", return_value="2032-03-01")
    def test_no_phantom_forecast(self, _today):
        c = self.conn
        aid = c.execute("INSERT INTO accounts(name,kind,opening,opening_year,opening_month) "
                        "VALUES('Resekassa','savings',10000,2032,1)").lastrowid
        for year, month in [(2031, 12), (2032, 1), (2032, 4)]:
            add(c, year, month, "savings_transfer", "Resor", kr(14), method="autogiro", account_id=aid, recurring=1)
        ledger = calc.account_ledger(c, aid, calendar_year=2032)
        self.assertEqual((ledger["actual_balance"], ledger["balance"]), (kr(114), kr(128)))
        self.assertEqual([r["actual"] for r in planning.forecast(c, 2032)][:4], [kr(-14), 0, 0, 0])


class NewSavings(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def test_timing_after_copy(self):
        c = self.conn
        add(c, 2031, 1, "autogiro", "Prov", kr(51), recurring=1, due_date="2031-01-31")
        add(c, 2031, 1, "autogiro", "Annan", kr(6), recurring=1)
        for m, last in [(2, 28), (3, 31)]:
            planning.apply(c, planning.preview(c, (2031, m-1), (2031, m)))
            rows = {r["label"]: r for r in server.month_payload(c, 2031, m)["items"]}
            row = rows["Prov"]
            date = f"2031-{m:02d}-{last}"
            self.assertEqual(row["due_date"], date)
            self.assertIsNone(rows["Annan"]["due_date"])
            period = dict(year=2031, month=m)
            self.assertEqual(calc.debit_status(row, period, date[:-2]+"08"), "pending")
            self.assertEqual(calc.debit_status(row, period, date), "automatic")
        status, *_ = self.c.req("PATCH", "/api/items/"+str(row["id"]), {"due_date": None},
                               headers={"If-Match": '"'+row["revision"]+'"'})
        self.assertEqual(status, 200)
        planning.apply(c, planning.preview(c, (2031, 3), (2031, 4)))
        rows = server.month_payload(c, 2031, 4)["items"]
        self.assertTrue(all(i["due_date"] is None and i["anchor_day"] is None for i in rows))

    def test_create_and_link_atomically(self):
        req = self.c.req
        body = dict(kind="savings_transfer", year=2020, month=3, budget=kr(44), method="autogiro", label="Fond")
        row = req("POST", "/api/items", body)[1]["items"][0]
        path = "/api/items/" + str(row["id"])
        headers = {"If-Match": '"' + row["revision"] + '"'}
        create = dict(new_savings=dict(name="Kassa", opening=kr(83)))
        self.assertEqual(req("PATCH", path, create, headers={"If-Match": '"inaktuell"'})[0], 409)
        self.assertEqual(req("PATCH", path, dict(create, budget_fx={}), headers=headers)[0], 400)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM accounts WHERE kind='savings'").fetchone()[0], 0)
        self.assertEqual(req("PATCH", path, create, headers=headers)[0], 200)
        self.assertEqual(req("POST", "/api/items", dict(body, **create))[0], 409)
        self.assertEqual(req("POST", "/api/items", dict(body, new_savings=dict(name="Kassa", owner="B")))[0], 200)
        result = req("GET", "/api/accounts?year=2020")[1]
        accounts = [a for a in result["accounts"] if a["kind"] == "savings"]
        self.assertEqual([a["actual_balance"] for a in accounts], [kr(127), None])
        self.assertEqual([a["id"] for a in accounts], [i["account_id"] for i in result["savings"]])
        self.assertEqual(len(result["savings"]), 2)
