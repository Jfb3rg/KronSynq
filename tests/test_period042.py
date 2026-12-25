"""Planerade priser och valutapris vid periodbyte. Endast fiktiva prov."""
import unittest

from app import calc, planning
from tests.helpers import kr
from tests.test_subs041 import Api


class PeriodChange(Api):
    def create_row(self, month=3, currency="SEK", changes=()):
        price = kr(100 if currency=="SEK" else 10)
        sid = self.create(start_date="2031-01-03", amount=price, currency=currency)
        for date, amount in changes:
            self.call("POST", f"subscriptions/{sid}/prices", valid_from=date, amount=kr(amount))
        calc.sync_subscriptions(self.conn, 2031, 1)
        calc.sync_subscriptions(self.conn, 2031, month)
        return self.call("GET", f"month/2031/{month}")["items"][0]

    def change(self, row, status=200, **values):
        return self.call("PATCH", f"items/{row['id']}", status, cycle="year",
                         period_revision=row["period"]["revision"], **values)

    def verify_next(self, amount, month=3):
        plan = planning.preview(self.conn, (2031, month), (2032, month))
        self.assertEqual([x["budget"] for x in plan["rows"]], [kr(amount)])
        self.assertEqual(planning.forecast(self.conn, 2032)[month-1]["bills"], kr(amount))
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, month), 1)
        self.assertEqual(calc.load_month(self.conn, 2032, month)[1][0]["budget"], kr(amount))

    def test_future_monthly_price_not_applied_to_year(self):
        row = self.create_row(changes=[("2031-06-03", 120)])
        old = calc.load_month(self.conn, 2031, 1)[1]
        self.change(row, budget=kr(1000), keep_prices=[])
        self.verify_next(1000)
        self.assertEqual(old, calc.load_month(self.conn, 2031, 1)[1])
        self.assertEqual(len(self.listed(row["subscription_id"])["prices"]), 2)

    def test_select_individual_price(self):
        row = self.create_row(changes=[("2031-06-03", 1050), ("2031-09-01", 120)])
        changes = row["period"]["changes"]
        self.change(row, 400, keep_prices=[999999])
        self.change(row, budget=kr(1000), keep_prices=[changes[0]["id"]])
        self.verify_next(1050)

    def test_first_month_requires_review(self):
        row = self.create_row(month=1, changes=[("2031-06-03", 120)])
        self.change(row, 409, budget=kr(1000))
        self.change(row, budget=kr(1000), keep_prices=[])
        self.verify_next(1000, 1)

    def test_schedule_edit_with_multiple_prices(self):
        row = self.create_row(changes=[("2031-06-03", 120)])
        sid = row["subscription_id"]
        old = self.listed(sid)["prices"]
        self.edit(sid, 409, cycle="year")
        self.edit(sid, 409, cycle="year", confirmed_prices=old[:1])
        self.edit(sid, cycle="year", confirmed_prices=old)

    def test_repeated_sek_amount_preserves_currency(self):
        row = self.create_row(currency="EUR")
        self.change(row, budget=row["budget"])
        self.conn.execute("INSERT INTO fx_rates(currency,date,rate_micro) VALUES('EUR','2032-01-01',12000000)")
        self.verify_next(120)

    def test_explicit_sek_conversion(self):
        row = self.create_row(currency="EUR")
        self.change(row, 400, budget=kr(800))
        self.change(row, budget=kr(800), confirm_sek=True)
        self.verify_next(800)

    def test_new_currency_quote(self):
        row = self.create_row(currency="EUR")
        self.change(row, budget=kr(1150), budget_fx=dict(currency="EUR", amount=kr(100), rate_micro=11500000))
        self.conn.execute("INSERT INTO fx_rates(currency,date,rate_micro) VALUES('EUR','2032-01-01',12000000)")
        self.verify_next(1200)

    def test_previously_saved_sek_amount(self):
        row = self.create_row(changes=[("2031-06-03", 120)])
        saved = self.call("PATCH", f"items/{row['id']}", budget=kr(1000))["items"][0]
        self.change(saved)
        self.verify_next(1000)

    def test_previously_saved_quote(self):
        row = self.create_row(currency="EUR")
        quote = dict(currency="EUR", amount=kr(100), rate_micro=11500000)
        saved = self.call("PATCH", f"items/{row['id']}", budget=kr(1150), budget_fx=quote)["items"][0]
        self.change(saved)
        self.conn.execute("INSERT INTO fx_rates(currency,date,rate_micro) VALUES('EUR','2032-01-01',12000000)")
        self.verify_next(1200)

    def test_previously_saved_sek_needs_confirmation(self):
        row = self.create_row(currency="EUR")
        saved = self.call("PATCH", f"items/{row['id']}", budget=kr(950))["items"][0]
        self.assertTrue(saved["period"]["confirm_sek"])
        self.change(saved, 400)
        self.change(saved, confirm_sek=True)
        self.verify_next(950)
