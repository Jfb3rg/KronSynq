"""Felaktiga externa referenser och datum ska inte bli interna serverfel."""
import unittest

from tests.helpers import ServerMixin


class InputTest(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def test_calendar_and_other_queries(self):
        for suffix in ("subscriptions/calendar?from=2031-02-29", "subscriptions/calendar?from=fel",
                       "subscriptions/calendar?months=fel", "subscriptions/calendar?months=0",
                       "subscriptions/calendar?months=25", "subscriptions/calendar?from=9999-12-01",
                       "subscriptions?today=2031-11-31", "notify/preview?today=2031-11-31",
                       "year/2031?compare=0000", "year/2031/drill?month=13", "year/0000"):
            with self.subTest(suffix=suffix):
                self.assertEqual(self.c.req("GET", "/api/" + suffix)[0], 400)
        self.assertEqual(self.c.req("GET", "/api/subscriptions/calendar?from=2032-02-29&months=24")[0], 200)
        self.assertEqual(self.c.req("POST", "/api/import/preview?year=fel", raw=b"")[0], 400)

    def test_invalid_references_do_not_change_data(self):
        for path, body in (("items", dict(kind="bill", account_id=812)),
                           ("items", dict(kind="debt_payment", debt_id=812)),
                           ("debts/812/balances", dict(balance=500)),
                           ("subscriptions/812/prices", dict(amount=800, valid_from="2031-02-01"))):
            with self.subTest(path=path):
                status, result, _ = self.c.req("POST", "/api/"+path, dict(year=2031, month=1, **body))
                self.assertEqual(status, 404, result)
        self.assertEqual(self.c.req("POST", "/api/debts/99999999999999999999/balances",
                                    dict(year=2031, month=1, balance=123))[0], 400)
        for table in ("items", "months", "debt_balances", "sub_prices"):
            self.assertEqual(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
