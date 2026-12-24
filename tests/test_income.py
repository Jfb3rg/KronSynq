"""Belopp och visningsgrupper i samma fiktiva månadsbudget."""
import unittest
from unittest.mock import patch

from app import calc
from tests.helpers import ServerMixin, kr


class IncomeTest(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.month = "/api/month/2032/4"
        self.request("PATCH", self.month, {"gross": kr(40000)})

    def request(self, method, path, body=None, expected=200):
        status, result, _ = self.c.req(method, path, body)
        self.assertEqual(status, expected, result)
        return result

    def add(self, kind, label, amount, **kwargs):
        return self.request("POST", "/api/items", dict(
            year=2032, month=4, kind=kind, label=label, budget=kr(amount), **kwargs))

    def test_create_and_update_salary(self):
        path = self.month + "/salary"
        d = self.request("POST", path, {"amount": kr(24500)})
        self.assertEqual(d["summary"]["income_total"], kr(24500))
        self.assertTrue(d["items"][0]["recurring"])
        self.request("POST", path, {"amount": kr(20000)}, 409)
        before = {"id": d["items"][0]["id"], "budget": kr(24500)}
        d = self.request("POST", path, {**before, "amount": kr(25000)})
        self.assertEqual(len(d["items"]), 1)
        self.assertEqual(d["summary"]["income_total"], kr(25000))
        self.request("POST", path, {**before, "amount": 0}, 409)
        self.assertEqual(d["summary"]["gross"], kr(40000))

    def test_salary_actual_and_multiple(self):
        d = self.add("net_salary", "Prov", 12000, actual=kr(11800), paid=True)
        self.add("benefit", "Bidrag", 100, actual=0)
        self.add("other_income", "Extra", 500)
        body = {"id": d["item_id"], "budget": kr(12000), "actual": kr(11800), "amount": kr(11900)}
        d = self.request("POST", self.month + "/salary", body)
        self.assertEqual(d["summary"]["other_income_total"], kr(500))
        self.assertEqual(d["summary"]["income_total"], kr(12400))
        self.assertTrue(d["items"][0]["paid"])
        self.assertEqual(d["items"][0]["budget"], kr(12000))
        self.assertEqual(d["items"][0]["actual"], kr(11900))
        self.add("net_salary", "Annan", 3000)
        self.request("POST", self.month + "/salary", {**body, "actual": kr(11900)}, 409)
        self.assertEqual(self.request("GET", self.month)["summary"]["income_total"], kr(15400))

    @patch("app.calc.iso_today", return_value="2032-03-31")
    def test_grouping_preserves_kind_and_totals(self, _today):
        self.add("bill", "Billån", 130, actual=kr(100))
        self.add("bill", "Betalkort", 220)
        self.add("autogiro", "Exempel LÅN", 320, method="autogiro")
        self.add("autogiro", "Låneskydd", 55)
        self.add("debt_payment", "Amortering", 50)
        self.add("card_sub", "Prenumeration", 25)
        d = self.add("savings_transfer", "Buffert", 140)
        s = d["summary"]
        self.assertEqual(s["bills"], {"fixed": kr(370), "autogiro": kr(515), "subs": kr(25)})
        self.assertEqual(s["bills_total"], kr(910))
        self.assertEqual(s["remaining"], kr(535))
        self.assertEqual(s["auto_pending"], kr(375))
        self.assertEqual(s["remaining"] + s["auto_pending"], s["bills_total"])
        self.assertEqual(s["debt_part"], kr(50))
        self.assertEqual(s["formulas"]["bills"]["result"], kr(910))
        self.assertEqual(sum(r["amount"] for r in s["formulas"]["bills"]["terms"]), kr(910))
        year = calc.year_summary(self.conn, 2032)
        for key, amount in (("fixed_only", 220), ("loans", 470), ("autogiro_only", 55), ("savings_part", 140)):
            self.assertEqual(s[key], kr(amount))
            self.assertEqual(year["totals"][key], kr(amount))
            self.assertEqual(sum(calc.eff(i) for i in calc.drill(self.conn, 2032, key, 4)), kr(amount))
        loans = calc.drill(self.conn, 2032, "loans")
        self.assertEqual([i["kind"] for i in loans], ["bill", "autogiro", "debt_payment"])
        self.assertEqual(loans[1]["method"], "autogiro")
