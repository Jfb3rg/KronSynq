"""Valutaoffert med fiktiva kurser. Inga nätverksanrop: fetch ersätts alltid av en attrapp."""
import datetime as dt
import unittest

from app import db, fx_quote
from tests.helpers import TempDataMixin

TODAY = dt.date(2026, 3, 10)


class FakeFetch:
    def __init__(self, payload=None, exc=None):
        self.payload, self.exc, self.urls = payload, exc, []

    def __call__(self, url):
        self.urls.append(url)
        if self.exc:
            raise self.exc
        return self.payload


def frank(date="2026-03-10", **rates):
    return {"amount": 1.0, "base": "SEK", "date": date, "rates": rates or {"EUR": 0.08, "USD": 0.1, "GBP": 0.0625}}


class FxQuoteTest(TempDataMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        fx_quote.clear_cache()

    def tearDown(self):
        fx_quote.clear_cache()
        super().tearDown()

    def set(self, key, value):
        with db.tx(self.conn):
            self.conn.execute("INSERT INTO settings(key, value) VALUES(?,?) "
                              "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def add_rate(self, cur, date, micro, source="manual"):
        with db.tx(self.conn):
            self.conn.execute("INSERT INTO fx_rates(currency, date, rate_micro, source) VALUES(?,?,?,?)",
                              (cur, date, micro, source))

    def quote(self, cur, amount, fetch):
        before = self.conn.total_changes
        q = fx_quote.quote(self.conn, cur, amount, fetch, today=TODAY)
        self.assertEqual(self.conn.total_changes, before, "offert får inte skriva till databasen")
        return q

    # --- hämtning ---

    def test_live_default_url_exact(self):
        f = FakeFetch(frank())
        q = self.quote("eur", 12_345, f)
        self.assertEqual(f.urls, [fx_quote.DEFAULT_URL])
        self.assertNotIn("12345", f.urls[0])
        self.assertEqual(q, {"sek": 154_313, "currency": "EUR", "amount": 12_345, "rate_micro": 12_500_000,
                             "date": "2026-03-10", "source": "live", "warning": ""})
        self.assertEqual(self.quote("GBP", 100, f)["rate_micro"], 16_000_000)

    def test_decimal_rounding_half_up(self):
        # 1/0.0871 SEK = 11.48105625... -> 11 481 056 mikro; 3 öre * kurs = 34.44 -> 34
        q = self.quote("EUR", 3, FakeFetch(frank(EUR=0.0871)))
        self.assertEqual(q["rate_micro"], 11_481_056)
        self.assertEqual(q["sek"], 34)
        # exakt halvt avrundas uppåt: 1 öre * 12.5 = 12.5 -> 13 (svar utan base = SEK per enhet)
        fx_quote.clear_cache()
        self.assertEqual(self.quote("USD", 1, FakeFetch({"date": "2026-03-10", "rates": {"USD": 12.5}}))["sek"], 13)

    def test_cache_same_day(self):
        f = FakeFetch(frank())
        self.quote("EUR", 100, f)
        self.quote("USD", 100, f)
        self.assertEqual(len(f.urls), 1)
        fx_quote.clear_cache()
        self.quote("EUR", 100, f)
        self.assertEqual(len(f.urls), 2)

    def test_failure_not_cached(self):
        bad = FakeFetch(exc=OSError("nät nere"))
        self.assertEqual(self.quote("EUR", 100, bad)["source"], "reserv")
        good = FakeFetch(frank())
        self.assertEqual(self.quote("EUR", 100, good)["source"], "live")
        self.assertEqual(len(good.urls), 1)

    def test_custom_url_only_when_auto_enabled(self):
        self.set("fx_auto_url", "https://kurser.example.invalid/sek")
        f = FakeFetch(frank())
        self.quote("EUR", 100, f)
        self.assertEqual(f.urls[-1], fx_quote.DEFAULT_URL)
        fx_quote.clear_cache()
        self.set("fx_auto_enabled", "1")
        self.quote("EUR", 100, f)
        self.assertEqual(f.urls[-1], "https://kurser.example.invalid/sek")
        fx_quote.clear_cache()
        self.set("fx_auto_url", "http://osaker.example.invalid/")
        self.quote("EUR", 100, f)
        self.assertEqual(f.urls[-1], fx_quote.DEFAULT_URL)

    def test_stale_live_rate_warns(self):
        q = self.quote("EUR", 100, FakeFetch(frank(date="2026-03-01")))
        self.assertEqual(q["source"], "live")
        self.assertIn("2026-03-01", q["warning"])
        fx_quote.clear_cache()
        self.assertEqual(self.quote("EUR", 100, FakeFetch(frank(date="2026-03-07")))["warning"], "")

    # --- reserv ---

    def test_fetch_error_uses_latest_local(self):
        self.add_rate("EUR", "2026-02-01", 11_000_000)
        self.add_rate("EUR", "2026-03-05", 11_200_000, "auto")
        self.add_rate("EUR", "2026-04-01", 99_000_000)  # framtida, ignoreras
        q = self.quote("EUR", 1_000, FakeFetch(exc=OSError("nät nere")))
        self.assertEqual((q["source"], q["rate_micro"], q["date"], q["sek"]), ("lokal", 11_200_000, "2026-03-05", 11_200))
        self.assertIn("Kunde inte hämta", q["warning"])
        self.assertIn("2026-03-05", q["warning"])

    def test_old_locked_reserve_row_not_reused(self):
        self.add_rate("EUR", "2026-03-01", 20_000_000, "reserv")
        q = self.quote("EUR", 100, FakeFetch(exc=TimeoutError()))
        self.assertEqual(q["source"], "reserv")
        self.assertEqual(q["rate_micro"], 11_500_000)

    def test_manual_fallback_warns_clearly(self):
        q = self.quote("USD", 10_000, FakeFetch(payload="inte json"))
        self.assertEqual((q["source"], q["date"], q["rate_micro"], q["sek"]), ("reserv", None, 10_500_000, 105_000))
        self.assertIn("reservkurs", q["warning"])
        self.assertIn("Kontrollera", q["warning"])

    def test_invalid_payloads_fall_back(self):
        for payload in ({"base": "EUR", "date": "2026-03-10", "rates": {"EUR": 1}},
                        frank(date="2026-03-11"), frank(date="10/3"),
                        frank(EUR=0), frank(EUR=-1), frank(EUR=True), frank(EUR=float("nan")),
                        {"date": "2026-03-10"}, frank(USD=0.1)):
            fx_quote.clear_cache()
            q = self.quote("EUR", 100, FakeFetch(payload))
            self.assertEqual(q["source"], "reserv", payload)
            self.assertTrue(q["warning"])

    def test_input_disabled_is_local_only(self):
        self.set("fx_input_enabled", "0")
        f = FakeFetch(frank())
        q = self.quote("GBP", 100, f)
        self.assertEqual(f.urls, [])
        self.assertEqual(q["source"], "reserv")
        self.add_rate("GBP", TODAY.isoformat(), 13_000_000)
        q = self.quote("GBP", 100, f)
        self.assertEqual((q["source"], q["warning"], q["sek"]), ("lokal", "", 1_300))
        self.assertEqual(f.urls, [])

    def test_no_rate_at_all(self):
        self.set("fx_fallback_GBP", "")
        with self.assertRaisesRegex(ValueError, "Kurs saknas för GBP"):
            self.quote("GBP", 100, FakeFetch(exc=OSError()))

    def test_no_db_writes_and_no_fx_rows(self):
        self.quote("EUR", 100, FakeFetch(frank()))
        self.quote("USD", 100, FakeFetch(exc=OSError()))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM fx_rates").fetchone()[0], 0)

    # --- validering ---

    def test_validation_swedish(self):
        f = FakeFetch(frank())
        for cur, amount, msg in (("SEK", 100, "Valutan"), ("JPY", 100, "Valutan"), (None, 100, "Valutan"),
                                 ("EUR", 1.5, "heltal"), ("EUR", "100", "heltal"), ("EUR", True, "heltal"),
                                 ("EUR", 0, "större än noll"), ("EUR", -5, "större än noll"),
                                 ("EUR", 10 ** 13, "orimligt")):
            with self.assertRaisesRegex(ValueError, msg):
                fx_quote.quote(self.conn, cur, amount, f, today=TODAY)
        with self.assertRaisesRegex(ValueError, "Ogiltigt datum"):
            fx_quote.quote(self.conn, "EUR", 100, f, today="2026-03-10")
        self.assertEqual(f.urls, [])


if __name__ == "__main__":
    unittest.main()
