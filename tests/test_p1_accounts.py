"""Historiska roller och planerat respektive bokfört saldo."""
import unittest
from unittest.mock import patch

from app import calc, db
from tests import test_ui
from tests.helpers import PASSWORD, ServerMixin, kr


class Accounts(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.tax = db.reserve_id(self.conn, "tax")
        self.c.req("GET", "/api/accounts?year=2031")

    def call(self, verb, path, status=200, **values):
        code, result, _ = self.c.req(verb, "/api/" + path, values or None)
        self.assertEqual(code, status, result if code != status else "")
        return result

    def item(self, kind, amount, **values):
        return self.call("POST", "items", year=2031, month=1, kind=kind, budget=kr(amount), **values)["item_id"]

    def balances(self):
        ledger = calc.account_ledger(self.conn, 1, calendar_year=2031)
        return ledger["balance"], ledger["actual_balance"]

    def test_payroll_role_and_plan(self):
        self.call("POST", "accounts", name="Extra", kind="bank")
        self.item("net_salary", 32000, paid=True)
        self.call("PATCH", "accounts/1", 409, kind="savings")
        self.assertEqual(self.balances(), (None, None))
        self.call("PATCH", "accounts/1", opening=kr(10000), opening_year=2031, opening_month=1)
        bill = self.item("bill", 15000)
        self.assertEqual(self.balances(), (kr(27000), kr(42000)))
        self.call("PATCH", "items/" + str(bill), paid=True)
        self.assertEqual(self.balances(), (kr(27000), kr(27000)))
        self.call("PATCH", "accounts/1", name="Mitt konto")
        self.assertEqual(self.balances(), (kr(27000), kr(27000)))

    def test_reserve_history(self):
        payment = self.item("reserve_payment", 400, account_id=self.tax, paid=True)
        for fields in [dict(kind="savings"), dict(purpose="transport"), dict(separate=False)]:
            self.call("PATCH", f"accounts/{self.tax}", 409, **fields)
        self.assertEqual(calc.year_summary(self.conn, 2031)["tax_actual"], kr(400))
        self.call("PATCH", f"items/{payment}", budget=kr(450))
        self.assertEqual(calc.year_summary(self.conn, 2031)["tax_actual"], kr(450))
        for result in ["accounts?year=2031", "month/2031/1"]:
            rows = self.call("GET", result)["accounts"]
            self.assertTrue(next(a for a in rows if a["id"] == self.tax)["structure_locked"])

    def test_plan_includes_invoice_transfer_and_future_debit_once(self):
        self.call("PATCH", "accounts/1", opening=kr(9000), opening_year=2031, opening_month=1)
        self.item("bill", 600, method="kreditkort")
        self.item("card_invoice", 600)
        self.item("reserve_alloc", 800, account_id=self.tax, paid=True)
        self.item("reserve_payment", 100, account_id=self.tax, paid=True)
        self.item("autogiro", 50, due_date="2031-01-27")
        with patch("app.calc.iso_today", return_value="2031-01-08"):
            self.assertEqual(self.balances(), (kr(7550), kr(8200)))
        with patch("app.calc.iso_today", return_value="2031-01-27"):
            self.assertEqual(self.balances(), (kr(7550), kr(8150)))

    @unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
    def test_edit_amount_and_locked_account(self):
        self.item("bill", 52, label="Prov")
        with test_ui.sync_playwright() as driver:
            browser = driver.chromium.launch()
            p = browser.new_page(viewport={"width": 1440, "height": 900})
            p.set_default_timeout(5000)
            p.goto(self.base + "/")
            p.get_by_label("Användarnamn").fill("testare")
            p.get_by_label("Lösenord").fill(PASSWORD)
            p.get_by_role("button", name="Logga in").click()
            p.locator("nav").wait_for()
            p.goto(self.base + "/#/manad/2031/1")
            amount = p.get_by_label("Budget Prov", exact=True)
            amount.fill("1..5")
            amount.press("Tab")
            p.get_by_text("Tidigare belopp behålls.", exact=False).wait_for()
            self.assertEqual(amount.input_value(), "52,00")
            self.assertEqual(self.conn.execute("SELECT budget FROM items").fetchone()[0], kr(52))
            amount.fill("1.234,56")
            with p.expect_response(lambda r: r.request.method == "PATCH") as result:
                amount.press("Tab")
            self.assertTrue(result.value.ok)
            self.assertEqual(self.conn.execute("SELECT budget FROM items").fetchone()[0], 123456)
            p.goto(self.base + "/#/konton/2031")
            p.locator("tr", has_text="Lönekonto").first.get_by_text("Ändra", exact=True).click()
            test_ui.expect(p.locator("dialog").get_by_role("combobox", name="Typ", exact=True)).to_be_disabled()
            browser.close()
