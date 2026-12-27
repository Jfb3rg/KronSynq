"""Abonnemang, valuta och aviseringar i 1.0.5, punkt 24–27 och 29. Enbart fiktiva uppgifter och ingen nättrafik."""
import datetime as dt
import unittest
from unittest import mock

from app import calc, notify
from tests import test_overview040, test_ui
from tests.helpers import ServerMixin, TempDataMixin, kr
from tests.test_calc import add

D = dt.date


def schedule(conn, name="Film", cycle="month", start="2031-01-05", amount=kr(89), currency="SEK", valid_from=None, **extra):
    row = dict(name=name, cycle=cycle, start_date=start, **extra)
    sid = conn.execute(f"INSERT INTO subscriptions({','.join(row)}) VALUES({','.join('?' * len(row))})",
                       list(row.values())).lastrowid
    if amount is not None:
        conn.execute("INSERT INTO sub_prices(sub_id,valid_from,amount,currency) VALUES(?,?,?,?)",
                     (sid, valid_from or start, amount, currency))
    return sid


def rate(conn, date, value, currency="EUR"):
    conn.execute("INSERT INTO fx_rates(currency,date,rate_micro) VALUES(?,?,?)", (currency, date, int(value * 1_000_000)))


def everything(conn):
    return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1,2")]
            for t in ("items", "months", "fx_rates", "subscriptions", "sub_prices", "meta")}


class Api(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def call(self, verb, url, **body):
        code, result, _ = self.c.req(verb, "/api/" + url, body if verb != "GET" else None)
        self.assertEqual(code, 200, result)
        return result

    def month(self, year, month):
        return self.call("GET", f"subscriptions?year={year}&month={month}")

    def listed(self, sid, year, month):
        return next(s for s in self.month(year, month)["subscriptions"] if s["id"] == sid)

    def charges(self, year):
        events = self.call("GET", f"subscriptions/calendar?from={year}-01-01")["events"]
        return [e for e in events if e["type"] == "charge"]


class SinglePayments(Api):
    """Punkt 24."""

    def states(self, sid, *periods):
        return [(s["state"], s["active"]) for s in (self.listed(sid, *p) for p in periods)]

    def test_single_charge_is_completed_after_its_month(self):
        once = schedule(self.conn, "Engångsköp", "once", "2031-02-05")
        life = schedule(self.conn, "Licens", "lifetime", "2031-02-05")
        schedule(self.conn, "Musik", amount=kr(50))
        periods = ((2031, 1), (2031, 2), (2031, 3), (2032, 5))
        self.assertEqual(self.states(once, *periods),
                         [("future", False), ("due", True), ("completed", False), ("completed", False)])
        self.assertEqual(self.states(life, *periods),
                         [("future", False), ("due", True), ("license", False), ("license", False)])
        # Köpen ingår aldrig bland de löpande schemana, inte heller under köpmånaden.
        for period in periods:
            data = self.month(*period)
            self.assertEqual((data["monthly_comparable_count"], data["monthly_comparable_total"]), (1, kr(50)), period)
        may = self.listed(once, 2031, 5)
        self.assertEqual((may["current_sek"], may["next_charge"], may["next_year"]), (kr(89), None, None))

    def test_payment_status_follows_the_month_row(self):
        sid = schedule(self.conn, "Engångsköp", "once", "2031-02-05", method="manuell")
        calc.sync_subscriptions(self.conn, 2031, 2)
        self.assertEqual(self.states(sid, (2031, 2), (2031, 5)), [("unpaid", True)] * 2)
        self.conn.execute("UPDATE items SET paid=1")
        self.assertEqual(self.states(sid, (2031, 2), (2031, 5)), [("completed", False)] * 2)
        # Ett kreditköp betalas via kortfakturan och kan aldrig vänta på en egen betalning.
        self.conn.execute("UPDATE items SET paid=0,method='kreditkort'")
        self.assertEqual(self.states(sid, (2031, 5)), [("completed", False)])

    def test_recurring_states(self):
        sid = schedule(self.conn, start="2031-02-05", end_date="2031-04-30", cancelled_on="2031-03-01")
        self.assertEqual([s for s, _ in self.states(sid, (2031, 1), (2031, 4), (2031, 5))], ["future", "cancelled", "ended"])


class LockedAmounts(Api):
    """Punkt 25."""

    def setUp(self):
        super().setUp()
        rate(self.conn, "2031-01-01", 10)
        self.sid = schedule(self.conn, "Moln", start="2031-04-05", amount=1000, currency="EUR", method="manuell")
        calc.sync_subscriptions(self.conn, 2031, 4)
        calc.sync_subscriptions(self.conn, 2031, 5)

    def test_same_amount_is_not_marked(self):
        event = self.charges(2031)[1]
        self.assertEqual((event["sek"], event["registered"]["sek"], event["registered"]["differs"]), (kr(100), kr(100), False))
        self.assertIsNone(self.charges(2031)[2]["registered"])

    def test_both_amounts_and_rates_are_returned_and_nothing_is_changed(self):
        rate(self.conn, "2031-04-20", 12)
        before = everything(self.conn)
        april, may, june = self.charges(2031)[:3]
        self.assertFalse(april["registered"]["differs"])
        self.assertEqual((may["sek"], may["rate_micro"], may["rate_date"]), (kr(120), 12_000_000, "2031-04-20"))
        saved = may["registered"]
        self.assertEqual((saved["sek"], saved["differs"], saved["difference"], saved["booked"]), (kr(100), True, -kr(20), False))
        self.assertEqual(saved["fx"], dict(amount=1000, currency="EUR", rate_micro=10_000_000,
                                           rate_date="2031-01-01", rate_source="manual"))
        self.assertEqual((june["sek"], june["registered"]), (kr(120), None))
        # Listan och nästa debitering visar samma skillnad som kalendern.
        row = self.listed(self.sid, 2031, 5)
        self.assertEqual((row["current_sek"], row["registered"]), (kr(120), saved))
        self.assertEqual((row["next_charge"], row["next_sek"], row["next_registered"]), ("2031-05-05", kr(120), saved))
        self.call("GET", "notify/preview?today=2031-05-04")
        self.assertEqual(calc.sync_subscriptions(self.conn, 2031, 5), 0)
        self.assertEqual(everything(self.conn), before)

    def test_actual_and_own_amount(self):
        rate(self.conn, "2031-04-20", 12)
        self.conn.execute("UPDATE items SET actual=?,paid=1 WHERE due_date='2031-05-05'", (kr(103),))
        saved = self.charges(2031)[1]["registered"]
        # Ett eget belopp följer ingen sparad kurs. Då visas ingen kurs i stället för en felaktig.
        self.assertEqual((saved["sek"], saved["booked"], saved["fx"]), (kr(103), True, None))
        self.conn.execute("UPDATE items SET actual=NULL,paid=0,budget=?,budget_fx=? WHERE due_date='2031-05-05'",
                          (kr(110), '{"amount":1000,"currency":"EUR","rate_micro":11000000,"date":"2031-05-01","source":"auto"}'))
        saved = self.charges(2031)[1]["registered"]
        self.assertEqual((saved["sek"], saved["fx"]["rate_micro"], saved["fx"]["rate_date"]), (kr(110), 11_000_000, "2031-05-01"))

    def test_fallback_rate_and_changed_price(self):
        self.conn.execute("INSERT OR REPLACE INTO settings VALUES('fx_fallback_USD','9000000')")
        schedule(self.conn, "Fiktiv tjänst", start="2031-06-10", amount=1000, currency="USD")
        event = next(e for e in self.charges(2031) if e["name"] == "Fiktiv tjänst")
        self.assertEqual((event["sek"], event["rate_source"], event["rate_micro"], event["rate_date"]),
                         (kr(90), "reserv", 9_000_000, None))
        film = schedule(self.conn, start="2031-06-05")
        calc.sync_subscriptions(self.conn, 2031, 6)
        self.conn.execute("UPDATE sub_prices SET amount=? WHERE sub_id=?", (kr(99), film))
        saved = self.listed(film, 2031, 6)["registered"]
        self.assertEqual((saved["sek"], saved["difference"], saved["fx"]), (kr(89), -kr(10), None))

    def test_own_row_with_same_name_but_never_another_schedule(self):
        schedule(self.conn, start="2031-07-05")
        add(self.conn, 2031, 7, "bill", " film ", kr(75), due_date="2031-07-09")
        add(self.conn, 2031, 8, "card_sub", "Film", 0)
        add(self.conn, 2031, 9, "card_sub", "Film", kr(60), subscription_id=self.sid)
        rows = [e["registered"] for e in self.charges(2031) if e["name"] == "Film"]
        self.assertEqual(rows[0]["sek"], kr(75))
        self.assertEqual(rows[1:3], [None, None])


class PartialTotal(Api):
    """Punkt 26."""

    def total(self, month=5):
        data = self.month(2031, month)
        return tuple(data["monthly_comparable_" + key] for key in ("total", "count", "missing"))

    def test_known_unknown_and_free(self):
        schedule(self.conn, "Känd", "year", amount=kr(1200))
        self.assertEqual(self.total(), (kr(100), 1, 0))
        schedule(self.conn, "Gratis", amount=0)
        self.assertEqual(self.total(), (kr(100), 2, 0))
        schedule(self.conn, "Utan pris", valid_from="2031-09-01")
        self.assertEqual(self.total(), (kr(100), 3, 1))
        self.assertEqual(self.total(9), (kr(189), 3, 0))
        schedule(self.conn, "Utan kurs", amount=1000, currency="GBP")
        self.conn.execute("INSERT OR REPLACE INTO settings VALUES('fx_fallback_GBP','')")
        self.assertEqual(self.total(), (kr(100), 4, 2))
        rows = {s["name"]: s["monthly_comparable"] for s in self.month(2031, 5)["subscriptions"]}
        self.assertEqual(rows, {"Känd": kr(100), "Gratis": 0, "Utan pris": None, "Utan kurs": None})

    def test_ended_and_single_without_price_are_not_missing(self):
        schedule(self.conn, "Avslutad", valid_from="2031-09-01", end_date="2031-03-31")
        schedule(self.conn, "Engång", "once", amount=None)
        self.assertEqual(self.total(), (0, 0, 0))


class Notices(TempDataMixin, unittest.TestCase):
    """Punkt 27."""

    def texts(self, today=D(2031, 3, 4), days=3):
        return [m["text"] for m in notify.upcoming(self.conn, today, days)]

    def sync(self, **fields):
        calc.sync_subscriptions(self.conn, 2031, 3)
        for key, value in fields.items():
            self.conn.execute(f"UPDATE items SET {key}=?", (value,))

    def test_only_unpaid_outgoing_rows(self):
        for kind, label, extra in (("net_salary", "Lön", dict(actual=kr(30000))), ("benefit", "Bidrag", {}),
                                   ("other_income", "Övrigt", {}), ("reserve_alloc", "Avsättning", {}),
                                   ("bill", "Autogiro", dict(method="autogiro")), ("bill", "Kreditköp", dict(method="kreditkort")),
                                   ("bill", "Betald", dict(paid=1)), ("bill", "Noll", dict(actual=0)),
                                   ("bill", "Hyra", dict(actual=kr(8100))), ("card_invoice", "Kortfaktura", {}),
                                   ("reserve_payment", "Fordonsskatt", {})):
            add(self.conn, 2031, 3, kind, label, kr(8000), due_date="2031-03-05", **extra)
        self.assertEqual([t.split()[0] for t in self.texts()], ["Hyra", "Kortfaktura", "Fordonsskatt"])
        self.assertIn("8\u00a0100,00", self.texts()[0])

    def test_synced_charge_gives_one_notice(self):
        schedule(self.conn, method="manuell")
        self.assertEqual(self.texts(), ["Film förnyas 2031-03-05"])
        self.sync()
        texts = self.texts()
        self.assertEqual(len(texts), 1, texts)
        self.assertRegex(texts[0], r"^Film 89,00.kr förfaller 2031-03-05$")
        self.sync(due_date=None)
        self.assertRegex("|".join(self.texts()), r"^Film 89,00.kr förfaller 2031-03-05$")
        self.sync(paid=1)
        self.assertEqual(self.texts(), [])

    def test_automatic_and_credit(self):
        for method in ("autogiro", "kreditkort"):
            with self.subTest(method=method):
                self.conn.execute("DELETE FROM items")
                self.conn.execute("DELETE FROM subscriptions")
                schedule(self.conn, method=method)
                self.sync()
                self.assertEqual(self.texts(), ["Film förnyas 2031-03-05"])
                self.assertEqual(self.texts(D(2031, 3, 5), 0), ["Film förnyas 2031-03-05"])
                self.sync(actual=kr(89))
                self.assertEqual(self.texts(), [])
                self.sync(actual=None, due_date="2031-03-20")
                self.assertEqual(self.texts(), [])
                self.assertEqual(self.texts(D(2031, 3, 19)), ["Film debiteras 2031-03-20"])
                self.sync(due_date="2031-03-02")
                self.assertEqual(self.texts(), [])

    def test_own_row_with_same_name(self):
        schedule(self.conn)
        add(self.conn, 2031, 3, "bill", "FILM", kr(75), due_date="2031-03-06")
        self.assertEqual(len(self.texts()), 1)
        self.assertIn("FILM", self.texts()[0])

    def test_notice_period(self):
        sid = schedule(self.conn, notice_days=0)
        self.assertEqual(self.texts(), ["Film förnyas 2031-03-05"])
        self.conn.execute("UPDATE subscriptions SET notice_days=1 WHERE id=?", (sid,))
        self.assertEqual(self.texts(), ["Sista dag att säga upp Film: 2031-03-04", "Film förnyas 2031-03-05"])

    def test_every_charge_in_a_long_window(self):
        schedule(self.conn)
        self.sync(paid=1)
        self.assertEqual(self.texts(days=60), ["Film förnyas 2031-04-05"])
        self.assertEqual(self.texts(D(2031, 4, 4), 60), ["Film förnyas 2031-04-05", "Film förnyas 2031-05-05"])

    def test_preview_is_local_and_read_only(self):
        schedule(self.conn, notice_days=1, method="manuell")
        self.sync()
        self.conn.execute("UPDATE settings SET value='1' WHERE key IN ('notify_ha_enabled','notify_tg_enabled')")
        before = everything(self.conn)
        with mock.patch("socket.socket", side_effect=AssertionError("nätanrop i förhandsvisning")):
            result = notify.preview(self.conn, D(2031, 3, 4))
        self.assertIs(result["dry_run"], True)
        self.assertEqual(len(result["messages"]), 2)
        self.assertEqual(everything(self.conn), before)


class NextCharge(Api):
    """Punkt 29."""

    def test_reference_day_and_year_boundary(self):
        sid = schedule(self.conn, "Årsfilm", "year", "2030-01-10", notice_days=30)
        self.assertEqual(self.month(2031, 12)["today"], "2031-12-01")
        december = self.listed(sid, 2031, 12)
        self.assertEqual((december["next_charge"], december["next_sek"], december["next_registered"], december["next_year"]),
                         (None, None, None, 2032))
        self.assertEqual(december["cancel_deadline"], "2031-12-11")  # Fristen infaller i december.
        january = self.listed(sid, 2032, 1)
        self.assertEqual((january["next_charge"], january["next_sek"], january["next_year"]), ("2032-01-10", kr(89), None))

    def test_no_link_when_nothing_follows(self):
        ended = schedule(self.conn, end_date="2031-12-31")
        single = schedule(self.conn, "Licens", "lifetime")
        self.assertEqual([self.listed(i, 2031, 12)["next_year"] for i in (ended, single)], [None, None])
        self.assertEqual(self.listed(ended, 2031, 12)["next_charge"], "2031-12-05")

    def test_zero_notice_has_no_deadline(self):
        sid = schedule(self.conn)
        self.assertIsNone(self.listed(sid, 2031, 5)["cancel_deadline"])


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class View(ServerMixin, unittest.TestCase):
    open = test_overview040.OverviewTest.open
    fits = test_overview040.OverviewTest.fits

    def setUp(self):
        super().setUp()
        self.c.setup()
        self.pw = test_ui.sync_playwright().start()
        self.addCleanup(self.pw.stop)
        self.browser = self.pw.chromium.launch()
        self.addCleanup(self.browser.close)
        self.errors = []

    def test_view(self):
        c = self.conn
        rate(c, "2031-01-01", 10)
        schedule(c, "Moln med ett ganska långt tjänstenamn", start="2031-04-05", amount=1000, currency="EUR", method="manuell")
        calc.sync_subscriptions(c, 2031, 5)
        rate(c, "2031-04-20", 12)
        schedule(c, "Engångsköp", "once")
        schedule(c, "Licens", "lifetime")
        schedule(c, "Utan pris", valid_from="2032-01-01")
        schedule(c, "Årsfilm", "year", "2030-01-10")
        before = everything(c)
        p = self.open("abonnemang/2031/5")
        tiles, rows = p.locator(".hero .tile"), p.locator(".sub-schedules tbody tr")
        expect = test_ui.expect
        expect(tiles.nth(0)).to_contain_text("Delsumma")
        expect(tiles.nth(0)).to_contain_text("3 aktiva scheman · jämförelse · 1 utan känt belopp ingår inte")
        expect(tiles.nth(1)).to_contain_text("1 avviker från månadens belopp")
        expect(tiles.nth(2)).to_contain_text("Nästa debitering från 2031-05-01")
        expect(tiles.nth(2)).to_contain_text("2031-05-05")
        expect(rows.filter(has_text="Engångsköp")).to_contain_text("slutförd")
        expect(rows.filter(has_text="Engångsköp")).not_to_contain_text("tills vidare")
        expect(rows.filter(has_text="Licens")).to_contain_text("livstidslicens")
        expect(rows.filter(has_text="Årsfilm").get_by_role("link", name="Visa 2032")).to_be_visible()
        cloud = rows.filter(has_text="Moln")
        p.locator(".sub-calendar summary").click()
        event = p.locator(".sub-calendar tr").filter(has_text="2031-05-05").filter(has_text="Moln")
        for place in (cloud, event):
            for text in ("120,00 kr", "kurs 12,0000 (2031-04-20)", "avviker", "I budgeten 100,00 kr",
                         "Skillnad −20,00 kr", "kurs 10,0000 (2031-01-01)"):
                expect(place).to_contain_text(text)
        self.fits(p)
        for width in (320, 390, 768, 1440):
            p.set_viewport_size(dict(width=width, height=850))
            # Kortet kan klippa innehåll utan att sidan blir bredare. Mät därför själva beloppen.
            self.assertEqual(p.locator(".sub-calendar").evaluate(
                "el => [...el.querySelectorAll('td, td *')].filter(x => x.getBoundingClientRect().right"
                " > el.getBoundingClientRect().right + 1).map(x => x.textContent)"), [], width)
            self.assertEqual(p.locator(".sub-calendar tr, .sub-schedules tbody tr").evaluate_all(
                """rows => rows.flatMap(row => {
                  const cells = [...row.cells].map(c => c.getBoundingClientRect());
                  return cells.flatMap((a, i) => cells.slice(i + 1).filter(b => a.left < b.right - 1 && b.left < a.right - 1
                    && a.top < b.bottom - 1 && b.top < a.bottom - 1).map(() => row.textContent)); })"""), [], width)
            test_ui.shot(p, f"abonnemang105-{width}.png")
        p.goto(self.base + "/#/abonnemang/2031/12")
        expect(tiles.nth(2)).to_contain_text("Nästa debitering från 2031-12-01")
        c.execute("DELETE FROM subscriptions WHERE cycle='month'")
        c.commit()
        p.reload()
        expect(tiles.nth(2)).to_contain_text("Inga fler 2031")
        expect(tiles.nth(2)).not_to_contain_text("kr")
        tiles.nth(2).get_by_role("link", name="Visa 2032").click()
        expect(tiles.nth(2)).to_contain_text("2032-01-10")
        self.assertEqual(self.errors, [])
        self.assertEqual(before["items"][0][:9], everything(c)["items"][0][:9])


if __name__ == "__main__":
    unittest.main()
