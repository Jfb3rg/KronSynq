"""Betalningsscheman, priser, frister och kurser i 0.4.1. Enbart fiktiva uppgifter och attrapper."""
import datetime as dt
import unittest
from unittest.mock import patch

from app import backup, calc, db, notify, planning, server, subs
from tests.helpers import ServerMixin, TempDataMixin, kr
from tests.test_calc import add

D = dt.date


class Api(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def call(self, verb, url, status=200, **body):
        code, result, _ = self.c.req(verb, "/api/" + url, body if verb != "GET" else None)
        self.assertEqual(code, status, result)
        return result

    def create(self, status=200, **other):
        body = dict(name="Film", cycle="month", start_date="2031-04-05", amount=kr(89))
        result = self.call("POST", "subscriptions", status, **{**body, **other})
        return self.conn.execute("SELECT MAX(id) FROM subscriptions").fetchone()[0] if status == 200 else result

    def edit(self, sid, status=200, **fields):
        return self.call("PATCH", f"subscriptions/{sid}", status, **fields)

    def raw(self, name="Film", cycle="month", start="2031-04-05", amount=kr(89), **extra):
        """Schema som fanns före skyddet."""
        row = dict(name=name, cycle=cycle, start_date=start, **extra)
        sid = self.conn.execute(f"INSERT INTO subscriptions({','.join(row)}) VALUES({','.join('?' * len(row))})",
                                list(row.values())).lastrowid
        self.conn.execute("INSERT INTO sub_prices(sub_id,valid_from,amount) VALUES(?,?,?)", (sid, start, amount))
        self.call("GET", "subscriptions")
        return sid

    def dates(self, year, months=12):
        events = self.call("GET", f"subscriptions/calendar?from={year}-01-01&months={months}")["events"]
        return [e["date"] for e in events if e["type"] == "charge"]

    def listed(self, sid, month=None):
        query = "" if month is None else "?year=%d&month=%d" % month
        return next(s for s in self.call("GET", "subscriptions" + query)["subscriptions"] if s["id"] == sid)


class Duplicates(Api):
    """Punkt 10."""

    def test_new_schedule(self):
        self.create()
        for other in ({}, dict(name="  FILM "), dict(cycle="year", start_date="2033-01-01"), dict(kind="bill"),
                      dict(cycle="once", start_date="2031-06-01"), dict(start_date="2030-01-01")):
            with self.subTest(**other):
                self.assertIn("eget namn", self.create(409, **other)["error"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sub_prices").fetchone()[0], 1)
        self.create(name="Film Plus")
        self.create(name="Film familj")
        self.assertEqual(calc.sync_subscriptions(self.conn, 2031, 5), 3)

    def test_separate_periods(self):
        self.create(end_date="2031-06-30")
        self.create(start_date="2031-07-01")
        self.create(start_date="2031-01-01", end_date="2031-04-04")
        self.create(409, start_date="2031-01-01", end_date="2031-04-05")
        # Ett engångsköp gäller bara sin egen dag.
        self.create(cycle="once", start_date="2030-12-01")

    def test_edit(self):
        first = self.create(end_date="2031-06-30")
        second = self.create(start_date="2031-07-01")
        other = self.create(name="Musik")
        before = [tuple(r) for r in self.conn.execute("SELECT * FROM subscriptions")]
        self.edit(first, 409, end_date=None)
        self.edit(first, 409, end_date="2031-07-01")
        self.edit(second, 409, start_date="2031-06-30")
        self.edit(other, 409, name=" film ")
        self.assertEqual([tuple(r) for r in self.conn.execute("SELECT * FROM subscriptions")], before)
        self.edit(first, name="Film", cycle="month", start_date="2031-04-05", end_date="2031-06-30", note="Egen")
        self.edit(second, cycle="quarter")

    def test_single_charge_to_recurring(self):
        once = self.create(cycle="once", start_date="2031-01-05")
        self.create()
        self.edit(once, 409, cycle="month")
        self.edit(once, 409, start_date="2031-04-05")
        self.edit(once, start_date="2031-02-05")

    def test_old_duplicate_can_be_ended_but_not_extended(self):
        self.raw()
        twin = self.raw(start="2031-05-05", end_date="2031-12-31")
        self.edit(twin, note="Dubblett")
        self.edit(twin, 409, end_date=None)
        self.edit(twin, end_date="2031-08-31", cancelled_on="2031-08-01")
        self.edit(twin, 409, end_date="2031-09-30")
        self.edit(twin, name="Film familj", end_date=None, cancelled_on=None)

    def test_month_view(self):
        self.create(cycle="once", start_date="2031-01-05", include_period=dict(year=2031, month=1), status=409)
        self.call("POST", "month/2031/1")
        self.create(cycle="once", start_date="2031-01-05", include_period=dict(year=2031, month=1))
        self.create()
        row = self.call("GET", "month/2031/1")["items"][0]
        self.call("PATCH", f"items/{row['id']}", 409, cycle="month", period_revision=row["period"]["revision"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0], 2)
        # Det avslutade engångsköpet blockerar inte en ändring av det löpande schemat.
        self.call("POST", "month/2031/5")
        row = self.call("GET", "month/2031/5")["items"][0]
        self.assertEqual(row["period"]["cycle"], "month")
        self.call("PATCH", f"items/{row['id']}", cycle="year", period_revision=row["period"]["revision"])


class PaymentDay(Api):
    """Punkt 13."""

    def month(self, year, month):
        calc.sync_subscriptions(self.conn, year, month)
        return self.call("GET", f"month/{year}/{month}")["items"][0]

    def change(self, row, cycle, status=200, **data):
        return self.call("PATCH", f"items/{row['id']}", status, cycle=cycle,
                         period_revision=row["period"]["revision"], **data)

    def test_interval_keeps_original_day(self):
        sid = self.create(start_date="2031-01-31")
        jan = self.month(2031, 1)
        feb = self.month(2031, 2)
        self.assertEqual(feb["due_date"], "2031-02-28")
        self.change(feb, "quarter", due_date="2031-02-28")
        self.assertEqual(self.dates(2031), ["2031-01-31", "2031-02-28", "2031-05-31", "2031-08-31", "2031-11-30"])
        self.assertEqual(self.month(2031, 1)["revision"], jan["revision"])
        self.assertEqual(self.conn.execute("SELECT end_date FROM subscriptions WHERE id=?", (sid,)).fetchone()[0],
                         "2031-01-31")
        # Ett andra byte i samma månad och en skottdag behåller också den 31:a.
        self.change(self.month(2031, 2), "month")
        self.assertEqual(self.dates(2032, 3), ["2032-01-31", "2032-02-29", "2032-03-31"])
        self.assertEqual([r["due_date"] for r in planning.charges(self.conn, (2031, 3), [])], ["2031-03-31"])

    def test_chosen_day_is_used(self):
        self.create(start_date="2031-01-31")
        self.change(self.month(2031, 2), "quarter", due_date="2031-02-20")
        self.assertEqual(self.dates(2031)[1:], ["2031-02-20", "2031-05-20", "2031-08-20", "2031-11-20"])

    def test_moved_debit_does_not_move_schedule(self):
        self.create(start_date="2031-01-31")
        row = self.month(2031, 2)
        self.call("PATCH", f"items/{row['id']}", due_date="2031-02-25")
        row = self.month(2031, 2)
        updated = self.change(row, "quarter")["items"][0]
        self.assertEqual(updated["due_date"], "2031-02-25")
        self.assertEqual(self.dates(2031)[1:3], ["2031-02-28", "2031-05-31"])

    def test_manual_monthly_row(self):
        add(self.conn, 2031, 2, "card_sub", "Film", kr(89), due_date="2031-02-28", anchor_day=31)
        self.change(self.call("GET", "month/2031/2")["items"][0], "quarter")
        self.assertEqual(self.dates(2031), ["2031-02-28", "2031-05-31", "2031-08-31", "2031-11-30"])

    def test_new_start_date_resets_day(self):
        self.create(start_date="2031-01-31")
        self.change(self.month(2031, 2), "quarter")
        sid = self.conn.execute("SELECT MAX(id) FROM subscriptions").fetchone()[0]
        self.listed(sid)  # Periodbytet har skapat ett nytt schema.
        self.edit(sid, start_date="2031-02-28", note="Oförändrat datum")
        self.assertEqual(self.dates(2031)[2], "2031-05-31")
        self.edit(sid, start_date="2031-02-27")
        self.edit(sid, start_date="2031-02-28")
        self.assertEqual(self.dates(2031)[2], "2031-05-28")


class Prices(Api):
    """Punkt 20."""

    def test_start_price_cannot_be_deleted(self):
        sid = self.create()
        prices = self.call("POST", f"subscriptions/{sid}/prices", valid_from="2031-09-01",
                           amount=kr(149))["subscriptions"][0]["prices"]
        error = self.call("DELETE", f"sub-prices/{prices[0]['id']}", 400)["error"]
        self.assertIn("2031-09-01", error)
        self.assertEqual([r["budget"] for r in planning.charges(self.conn, (2031, 5), [])], [kr(89)])
        self.call("POST", f"subscriptions/{sid}/prices", valid_from="2031-04-05", amount=kr(99))
        self.assertEqual([r["budget"] for r in planning.charges(self.conn, (2031, 5), [])], [kr(99)])
        self.call("DELETE", f"sub-prices/{prices[1]['id']}")
        self.call("DELETE", f"sub-prices/{prices[0]['id']}", 400)

    def test_obsolete_first_price_can_be_deleted(self):
        sid = self.create()
        prices = self.call("POST", f"subscriptions/{sid}/prices", valid_from="2031-09-01",
                           amount=kr(149))["subscriptions"][0]["prices"]
        self.edit(sid, start_date="2031-09-05")
        self.call("DELETE", f"sub-prices/{prices[0]['id']}")

    def test_missing_price_is_shown_not_guessed(self):
        sid = self.raw()
        self.conn.execute("UPDATE sub_prices SET valid_from='2031-09-01',amount=?", (kr(149),))
        self.assertIsNone(subs.price_at([dict(valid_from="2031-09-01", amount=1)], D(2031, 8, 31)))
        may = self.listed(sid, (2031, 5))
        self.assertEqual((may["current"], may["next_sek"], may["next_price_missing"]), (None, None, True))
        self.assertEqual(self.call("GET", "subscriptions?year=2031&month=5")["monthly_comparable_total"], 0)
        events = [e for e in self.call("GET", "subscriptions/calendar?from=2031-01-01")["events"]]
        self.assertEqual([(e["sek"], e["price_missing"]) for e in events], [(None, True)] * 5 + [(kr(149), False)] * 4)
        self.assertEqual(list(planning.charges(self.conn, (2031, 5), [])), [])

    def test_earlier_start_needs_price(self):
        sid = self.create(start_date="2031-04-20")
        self.edit(sid, start_date="2031-04-05")
        self.assertEqual(self.listed(sid)["prices"][0]["valid_from"], "2031-04-05")
        self.assertIn("2031-02-05", self.edit(sid, 400, start_date="2031-02-05")["error"])
        self.assertEqual(self.listed(sid)["start_date"], "2031-04-05")
        self.call("POST", f"subscriptions/{sid}/prices", valid_from="2031-02-01", amount=kr(79))
        self.edit(sid, start_date="2031-02-05")
        self.assertEqual([r["budget"] for r in planning.charges(self.conn, (2031, 3), [])], [kr(79)])

    def test_booked_history_is_untouched(self):
        sid = self.create()
        calc.sync_subscriptions(self.conn, 2031, 4)
        self.conn.execute("UPDATE items SET paid=1,actual=?", (kr(91),))
        before = calc.load_month(self.conn, 2031, 4)[1]
        self.call("POST", f"subscriptions/{sid}/prices", valid_from="2031-04-05", amount=kr(120))
        self.edit(sid, start_date="2031-04-01", cycle="quarter")
        self.assertEqual(calc.load_month(self.conn, 2031, 4)[1], before)


class Rates(Api):
    """Punkt 21. Kurstjänsten är alltid en attrapp."""

    def setUp(self):
        super().setUp()
        self.call("PATCH", "settings", _before=self.c.req("GET", "/api/settings")[1]["settings"], fx_auto_enabled=True, fx_auto_url="https://kurs.example/latest")

    def fetch(self, payload, status=200):
        with patch.object(server, "AUTO_FX_FETCHER", return_value=payload):
            return self.call("POST", "fx/auto", status)

    def test_invalid_answers_leave_rates_unchanged(self):
        tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
        good = {"EUR": 0.08}
        for payload in (dict(base="SEK", date="2099-01-01", rates=good), dict(base="SEK", date=tomorrow, rates=good),
                        dict(base="SEK", date="10/3", rates=good), dict(base="EUR", rates=good), dict(base="SEK"), [],
                        dict(date="2025-01-02", rates={"EUR": True, "USD": -1, "GBP": float("inf")}),
                        dict(date="2025-01-02", rates={"EUR": 10 ** 9})):
            with self.subTest(payload=payload):
                self.assertTrue(self.fetch(payload, 502)["error"])
                self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM fx_rates").fetchone()[0], 0)

    def test_same_rate_as_direct_input(self):
        # 0,5 mikro avrundas uppåt. round() ger annars närmaste jämna tal.
        payload = dict(date=dt.date.today().isoformat(), rates={"EUR": 11.0000005, "USD": "10.5", "GBP": 0.0000005})
        rates = {r["currency"]: r["rate_micro"] for r in self.fetch(payload)["rates"]}
        self.assertEqual(rates, {"EUR": 11_000_001, "USD": 10_500_000, "GBP": 1})
        server.fx_quote.clear_cache()
        self.addCleanup(server.fx_quote.clear_cache)
        with patch.object(server, "AUTO_FX_FETCHER", return_value=payload):
            for currency, rate in rates.items():
                self.assertEqual(self.call("POST", "fx/quote", currency=currency, amount=100)["rate_micro"], rate)

    def test_locked_rate_is_kept(self):
        today = dt.date.today().isoformat()
        self.conn.execute("INSERT INTO fx_rates(currency,date,rate_micro,locked) VALUES('EUR',?,11000000,1)", (today,))
        self.assertEqual(self.fetch(dict(date=today, rates={"EUR": 12}))["updated"], 0)
        self.assertEqual(self.conn.execute("SELECT rate_micro FROM fx_rates").fetchone()[0], 11_000_000)


class Deadlines(Api):
    """Punkt 22 och 27."""

    def calendar(self, year):
        events = self.call("GET", f"subscriptions/calendar?from={year}-01-01")["events"]
        return [e["date"] for e in events if e["type"] == "cancel_deadline"]

    def test_missed_deadline_across_new_year(self):
        sid = self.create(cycle="year", start_date="2030-01-10", notice_days=60)
        november, december = (self.listed(sid, (2031, m)) for m in (11, 12))
        self.assertEqual(november["cancel_deadline"], "2031-11-11")
        self.assertNotIn("missed_deadline", november)
        self.assertEqual((december["missed_deadline"], december["missed_renewal"]), ("2031-11-11", "2032-01-10"))
        self.assertEqual((december["next_charge"], december["next_sek"], december["cancel_deadline"]), (None, None, None))
        self.assertEqual(self.dates(2031), ["2031-01-10"])
        self.assertEqual(self.calendar(2031), ["2031-11-11"])
        self.edit(sid, cancelled_on="2031-11-01", end_date="2032-01-09")
        self.assertNotIn("missed_deadline", self.listed(sid, (2031, 12)))

    def test_first_charge_is_not_a_renewal(self):
        sid = self.create(cycle="year", start_date="2031-04-01", notice_days=30)
        for month in (1, 3, 4, 12):
            row = self.listed(sid, (2031, month))
            self.assertIsNone(row["cancel_deadline"], month)
            self.assertNotIn("missed_deadline", row, month)
        self.assertEqual((self.calendar(2031), self.calendar(2032)), ([], ["2032-03-02"]))
        self.assertEqual(self.listed(sid, (2032, 1))["cancel_deadline"], "2032-03-02")

    def test_calendar_list_and_notice_agree(self):
        for cycle, start, days in (("month", "2031-04-15", 20), ("month", "2031-04-15", 60), ("quarter", "2031-01-31", 30),
                                   ("halfyear", "2030-08-31", 45), ("year", "2030-01-10", 60)):
            with self.subTest(cycle=cycle, days=days):
                self.conn.execute("DELETE FROM subscriptions")
                self.raw(cycle=cycle, start=start, notice_days=days)
                expected = {d for year in (2030, 2031, 2032) for d in self.calendar(year)}
                self.assertTrue(all(d >= start for d in expected))
                row, seen, told = dict(self.conn.execute("SELECT * FROM subscriptions").fetchone()), set(), set()
                for n in range(3 * 365 + 1):
                    today = D(2030, 1, 1) + dt.timedelta(days=n)
                    seen.add(subs.cancel_deadline(row, today).isoformat())
                    told.update(m["date"] for m in notify.upcoming(self.conn, today, 0)
                                if m["text"].startswith("Sista dag"))
                self.assertEqual(told, expected)
                self.assertEqual({d for d in seen if d < "2033"}, expected)

    def test_first_debit_text(self):
        self.create(start_date="2031-04-05")
        texts = [[m["text"] for m in notify.upcoming(self.conn, D(2031, m, 5), 0) if "debiteras" in m["text"]
                  or "förnyas" in m["text"]] for m in (4, 5)]
        self.assertEqual(texts, [["Film debiteras första gången 2031-04-05"], ["Film förnyas 2031-05-05"]])


class Migration(TempDataMixin, unittest.TestCase):
    def test_existing_database(self):
        c = self.conn
        c.execute("ALTER TABLE subscriptions DROP COLUMN anchor_day")
        c.execute("INSERT INTO users(username,pw_hash) VALUES('testare','fiktiv')")
        c.execute("INSERT INTO subscriptions(id,name,cycle,start_date) VALUES(7,'Film','month','2030-01-31')")
        c.execute("INSERT INTO sub_prices(sub_id,valid_from,amount) VALUES(7,'2030-01-31',8900)")
        add(c, 2030, 1, "card_sub", "Film", kr(89), subscription_id=7, paid=1)
        db.init_db()
        db.init_db()
        copies = backup.list_backups()
        self.assertEqual(len(copies), 1)
        old = db.connect(backup.backup_path(copies[0]["name"]))
        self.addCleanup(old.close)
        self.assertNotIn("anchor_day", dict(old.execute("SELECT * FROM subscriptions").fetchone()))
        self.assertIsNone(c.execute("SELECT anchor_day FROM subscriptions").fetchone()[0])
        self.assertEqual(tuple(c.execute("SELECT paid,subscription_id FROM items").fetchone()), (1, 7))
        self.assertEqual(c.execute("SELECT amount FROM sub_prices").fetchone()[0], 8900)
        self.assertEqual(calc.sync_subscriptions(c, 2030, 2), 1)
        # Återställning av en äldre kopia lägger till kolumnen igen.
        c.close()
        backup.restore_from_path(backup.backup_path(copies[0]["name"]))
        self.conn = db.connect()
        self.assertIn("anchor_day", dict(self.conn.execute("SELECT * FROM subscriptions").fetchone()))


if __name__ == "__main__":
    unittest.main()
