"""Abonnemang: perioder, årsskifte, kort februari, livstid, prisändring och valuta."""
import datetime as dt
import unittest

from app import calc, subs
from tests.helpers import TempDataMixin, kr

D = dt.date


class ScheduleTest(unittest.TestCase):
    def test_short_february_and_year_end(self):
        s = {"cycle": "month", "start_date": "2024-12-31", "end_date": None}
        ds = subs.charge_dates(s, D(2024, 12, 1), D(2025, 4, 30))
        self.assertEqual(ds, [D(2024, 12, 31), D(2025, 1, 31), D(2025, 2, 28), D(2025, 3, 31), D(2025, 4, 30)])
        ds = subs.charge_dates({"cycle": "month", "start_date": "2024-01-31"}, D(2024, 2, 1), D(2024, 2, 29))
        self.assertEqual(ds, [D(2024, 2, 29)])  # skottår

    def test_yearly(self):
        s = {"cycle": "year", "start_date": "2024-11-15"}
        self.assertEqual(subs.charge_dates(s, D(2025, 1, 1), D(2025, 12, 31)), [D(2025, 11, 15)])
        self.assertEqual(subs.comparable_monthly("year", kr(1200)), kr(100))
        self.assertEqual(subs.comparable_monthly("quarter", kr(300)), kr(100))

    def test_lifetime_never_renews(self):
        s = {"cycle": "lifetime", "start_date": "2025-03-10"}
        self.assertEqual(subs.charge_dates(s, D(2025, 1, 1), D(2035, 12, 31)), [D(2025, 3, 10)])
        self.assertIsNone(subs.next_charge(s, D(2025, 3, 11)))
        self.assertEqual(subs.comparable_monthly("lifetime", kr(999)), 0)

    def test_cancelled(self):
        s = {"cycle": "month", "start_date": "2025-01-05", "end_date": "2025-03-31", "cancelled_on": "2025-02-10"}
        self.assertEqual(len(subs.charge_dates(s, D(2025, 1, 1), D(2025, 12, 31))), 3)


class SyncTest(TempDataMixin, unittest.TestCase):
    def _sub(self, name, cycle, start, amount, cur="SEK"):
        sid = self.conn.execute("INSERT INTO subscriptions(name, cycle, start_date) VALUES(?,?,?)",
                                (name, cycle, start)).lastrowid
        self.conn.execute("INSERT INTO sub_prices(sub_id, valid_from, amount, currency) VALUES(?,?,?,?)",
                          (sid, start, amount, cur))
        return sid

    def test_yearly_fee_single_charge(self):
        self._sub("Årsavgift", "year", "2025-03-01", kr(1200))
        total = 0
        for m in range(1, 13):
            calc.sync_subscriptions(self.conn, 2025, m)
            total += calc.month_summary(self.conn, 2025, m)[2]["bills"]["subs"]
        self.assertEqual(total, kr(1200))
        n = self.conn.execute("SELECT COUNT(*) FROM items WHERE subscription_id IS NOT NULL").fetchone()[0]
        self.assertEqual(n, 1)
        calc.sync_subscriptions(self.conn, 2025, 3)  # idempotent
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], 1)

    def test_price_change_keeps_history(self):
        sid = self._sub("Streaming", "month", "2025-01-10", kr(129))
        calc.sync_subscriptions(self.conn, 2025, 1)
        self.conn.execute("INSERT INTO sub_prices(sub_id, valid_from, amount, currency) VALUES(?,?,?,?)",
                          (sid, "2025-02-01", kr(149), "SEK"))
        calc.sync_subscriptions(self.conn, 2025, 2)
        jan = calc.month_summary(self.conn, 2025, 1)[2]["bills"]["subs"]
        feb = calc.month_summary(self.conn, 2025, 2)[2]["bills"]["subs"]
        self.assertEqual((jan, feb), (kr(129), kr(149)))

    def test_currency_locked_rate(self):
        self.conn.execute("INSERT INTO fx_rates(currency, date, rate_micro) VALUES('EUR','2025-01-01', 11000000)")
        self._sub("Molntjänst", "month", "2025-01-15", 1000, "EUR")  # 10,00 EUR
        calc.sync_subscriptions(self.conn, 2025, 1)
        it = self.conn.execute("SELECT * FROM items").fetchone()
        self.assertEqual(it["budget"], kr(110))
        self.assertEqual(self.conn.execute("SELECT locked FROM fx_rates WHERE id=?", (it["fx_rate_id"],)).fetchone()[0], 1)
        # ny kurs påverkar inte historik
        self.conn.execute("INSERT INTO fx_rates(currency, date, rate_micro) VALUES('EUR','2025-02-01', 12000000)")
        calc.sync_subscriptions(self.conn, 2025, 2)
        b = [r[0] for r in self.conn.execute("SELECT budget FROM items ORDER BY due_date")]
        self.assertEqual(b, [kr(110), kr(120)])

    def test_fallback_rate_used_and_locked(self):
        self._sub("Spel", "once", "2025-05-05", 500, "USD")
        calc.sync_subscriptions(self.conn, 2025, 5)
        it = self.conn.execute("SELECT * FROM items").fetchone()
        self.assertEqual(it["budget"], kr(52.5))   # reservkurs 10,50
        r = self.conn.execute("SELECT * FROM fx_rates WHERE id=?", (it["fx_rate_id"],)).fetchone()
        self.assertEqual((r["source"], r["locked"]), ("reserv", 1))

    def test_auto_rate_parse(self):
        date, r = subs.parse_auto_rates({"base": "SEK", "date": "2025-01-02", "rates": {"EUR": 0.08, "USD": "x"}})
        self.assertEqual(r, {"EUR": 12500000})


if __name__ == "__main__":
    unittest.main()
