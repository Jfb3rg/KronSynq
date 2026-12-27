"""Ändringar i framtida budgetar. Endast lokala testuppgifter."""
import unittest
from unittest.mock import patch

from app import calc, db, history
from tests import test_ui
from tests.helpers import PASSWORD, ServerMixin, kr
from tests.test_calc import add


class Review(ServerMixin, unittest.TestCase):
    path = "subscriptions/review/2032/1"

    def setUp(self):
        super().setUp()
        self.c.setup()
        self.create()

    def call(self, verb, path, status=200, **body):
        code, result, _ = self.c.req(verb, "/api/" + path, body or None)
        self.assertEqual(code, status, result if code != status else None)
        return result

    def create(self, **fields):
        data = dict(name="Provfilm", start_date="2032-01-15", amount=kr(80), cycle="month")
        self.call("POST", "subscriptions", **{**data, **fields})

    def sync(self, *months):
        for m in months:
            calc.sync_subscriptions(self.conn, 2032, m)

    def plan(self):
        return self.call("GET", self.path)

    def save(self, plan, selected=None, status=200):
        if selected is None:
            selected = [c["key"] for c in plan["changes"]]
        return self.call("POST", self.path, status, revision=plan["revision"], selected=selected)

    def price(self, amount=kr(110), currency="SEK"):
        self.call("POST", "subscriptions/1/prices", valid_from="2032-02-01", amount=amount, currency=currency)

    def items(self, m):
        return calc.load_month(self.conn, 2032, m)[1]

    def undo(self, status=200):
        entry, = self.plan()["undo"]
        self.call("POST", f"month/2032/{entry['month']}/undo-change", status, token=entry["change"]["token"])

    def pause(self):
        self.sync(*range(1, 13))
        self.call("PATCH", "subscriptions/1", end_date="2032-02-29", cancelled_on="2032-02-10")
        self.create(restart_of=1, start_date="2032-08-20", amount=kr(130), method="kreditkort")

    def test_pause_restart_credit_and_undo(self):
        self.pause()
        previous = [history.snapshot(self.conn, (2032, m)) for m in range(1, 13)]
        p = self.plan()
        self.assertEqual([x["month"] for x in p["changes"]], list(range(3, 13)))
        self.assertEqual([x["month"] for x in p["changes"] if not x["after"]], list(range(3, 8)))
        self.assertTrue(all(x["restart"] for x in p["changes"][5:]))
        self.save(p)
        for m in range(3, 8):
            self.assertFalse(self.items(m))
        for m in range(8, 13):
            r, = self.items(m)
            self.assertEqual((r["subscription_id"], r["budget"], r["method"]), (2, kr(130), "kreditkort"))
            self.assertEqual(calc.month_summary(self.conn, 2032, m)[2]["real"]["out"], 0)
        self.assertFalse(self.plan()["changes"])
        self.undo()
        self.assertEqual(previous, [history.snapshot(self.conn, (2032, m)) for m in range(1, 13)])

    def test_only_selected_and_revision(self):
        self.sync(1, 2, 3, 4)
        self.price()
        original = self.plan()
        for bad in ([], [1, 1], [True], [-1], [3], ["0"], None):
            self.call("POST", self.path, 409, revision=original["revision"], selected=bad)
        self.price(kr(115))
        self.save(original, status=409)
        self.assertEqual(self.items(2)[0]["budget"], kr(80))
        plan = self.plan()
        self.save(plan, [1])
        self.save(plan, [1], 409)
        self.assertEqual([self.items(m)[0]["budget"] for m in range(1, 5)], list(map(kr, (80, 80, 115, 80))))
        self.undo()
        self.assertEqual(self.items(3)[0]["budget"], kr(80))

    def test_moved_to_next_year_no_future_price_leaks(self):
        self.sync(3, 4, 5)
        self.call("PATCH", "subscriptions/1", start_date="2033-01-15")
        plan = self.plan()
        self.assertEqual([x["month"] for x in plan["changes"]], [3, 4, 5])
        self.assertTrue(all(x["after"] is None for x in plan["changes"]))
        self.save(plan, [1])
        self.assertFalse(self.items(4))
        self.undo()
        self.assertEqual(self.items(4)[0]["budget"], kr(80))

    def test_two_undos_when_later_month_reuses_an_id(self):
        self.create(name="Bok", amount=kr(70))
        self.sync(3, 4)
        mid = self.items(4)[0]["month_id"]
        before = history.snapshot(self.conn, (2032, 4))
        self.conn.execute("UPDATE months SET note='Min text' WHERE id=?", (mid,))
        history.record(self.conn, [before], "month")
        self.price()
        self.save(self.plan())
        self.call("PATCH", "subscriptions/2", end_date="2032-02-28")
        old_ids = [r["id"] for r in self.items(4) if r["label"] == "Bok"]
        self.save(self.plan())
        add(self.conn, 2032, 6, "bill", "Nytt", kr(500))
        self.assertIn(self.items(6)[0]["id"], old_ids)
        self.undo()
        self.undo()
        for m in (3, 4):
            self.assertEqual({i["label"]: i["budget"] for i in self.items(m)}, {"Provfilm":kr(80), "Bok":kr(70)})
        self.assertEqual(self.items(6)[0]["label"], "Nytt")
        change = history.summary(self.conn, (2032, 4))
        self.assertIsNotNone(change)
        self.call("POST", "month/2032/4/undo-change", token=change["token"])
        self.assertEqual(calc.load_month(self.conn, 2032, 4)[0]["note"], "")

    def test_existing_months_annual_and_unlinked(self):
        self.call("PATCH", "subscriptions/1", cycle="year", start_date="2032-04-15")
        for m in range(1, 13):
            db.get_or_create_month(self.conn, 2032, m)
        db.get_or_create_month(self.conn, 2033, 4)
        p = self.plan()
        self.assertEqual([r["month"] for r in p["changes"]], [4])
        self.save(p)
        self.assertFalse(calc.load_month(self.conn, 2033, 4)[1])
        self.assertEqual(self.items(4)[0]["budget"], kr(80))
        self.undo()
        self.assertFalse(self.items(4))
        add(self.conn, 2032, 4, "bill", " PROVfilm ", kr(99))
        self.assertFalse(self.plan()["changes"])

    def test_protect_prior_dates_paid_actual_done_and_checks(self):
        self.sync(*range(1, 10))
        self.price()
        self.conn.execute("UPDATE items SET paid=1 WHERE id=?", (self.items(4)[0]["id"],))
        self.conn.execute("UPDATE items SET actual=0 WHERE id=?", (self.items(5)[0]["id"],))
        mid = self.items(6)[0]["month_id"]
        history.put(self.conn, f"month-status-{mid}", "done")
        self.conn.execute("INSERT INTO reserve_checks(account_id,year,month,balance) VALUES(1,2032,7,0)")
        with patch("app.calc.iso_today", return_value="2032-03-16"):
            self.assertEqual([x["month"] for x in self.plan()["changes"]], [8, 9])
            self.path = "subscriptions/review/2032/9"
            self.assertEqual([x["month"] for x in self.plan()["changes"]], [9])
            plan = self.plan()
            self.conn.execute("UPDATE items SET paid=1 WHERE id=?", (self.items(9)[0]["id"],))
            self.save(plan, status=409)

    def test_protect_later_edit_during_undo(self):
        self.sync(2, 3)
        self.price()
        self.save(self.plan())
        self.conn.execute("UPDATE items SET note='Ny text' WHERE id=?", (self.items(3)[0]["id"],))
        self.undo(409)
        self.assertEqual(self.items(2)[0]["budget"], kr(110))
        self.assertEqual(self.items(3)[0]["note"], "Ny text")

    def test_rate_only_keeps_locked_amount_and_new_price_requires_choice(self):
        self.price(kr(10), "EUR")
        self.conn.execute("INSERT INTO fx_rates(currency,date,rate_micro) VALUES('EUR','2032-02-01',10000000)")
        self.sync(2, 3)
        old = self.items(2)[0]
        self.conn.execute("INSERT INTO fx_rates(currency,date,rate_micro) VALUES('EUR','2032-02-05',12000000)")
        self.assertFalse(self.plan()["changes"])
        self.price(kr(15), "EUR")
        p = self.plan()
        self.assertEqual(p["changes"][0]["after"]["budget"], kr(180))
        self.assertEqual(self.conn.execute("SELECT locked FROM fx_rates WHERE id=2").fetchone()[0], 0)
        self.save(p, [0])
        self.assertEqual(self.items(3)[0]["budget"], kr(100))
        self.assertEqual(self.items(2)[0]["fx_rate_id"], 2)
        self.assertEqual(self.items(2)[0]["note"].count("EUR"), 1)
        self.undo()
        self.assertEqual(self.items(2)[0], old)

    def test_no_invisible_change_and_preserve_local_details(self):
        self.sync(3)
        self.conn.execute("UPDATE items SET note='Min text', category='Egen', orig_currency=NULL, orig_amount=NULL")
        self.assertFalse(self.plan()["changes"])
        self.price()
        self.save(self.plan())
        item, = self.items(3)
        self.assertEqual((item["note"], item["category"], item["budget"]), ("Min text", "Egen", kr(110)))

    def test_restart_same_foreign_price_keeps_locked_kronor(self):
        self.price(kr(10), "EUR")
        self.conn.execute("INSERT INTO fx_rates(currency,date,rate_micro) VALUES('EUR','2032-01-01',10000000)")
        self.sync(8)
        self.call("PATCH", "subscriptions/1", end_date="2032-02-29")
        self.create(restart_of=1, start_date="2032-08-20", amount=kr(10), currency="EUR")
        self.conn.execute("INSERT INTO fx_rates(currency,date,rate_micro) VALUES('EUR','2032-08-01',12000000)")
        p = self.plan()
        self.assertTrue(p["changes"][0]["restart"])
        self.assertEqual(p["changes"][0]["after"]["budget"], kr(100))
        self.save(p)
        item, = self.items(8)
        self.assertEqual((item["subscription_id"], item["budget"], item["fx_rate_id"]), (2, kr(100), 1))
        self.assertFalse(self.plan()["changes"])
        self.undo()
        self.assertEqual(self.items(8)[0]["subscription_id"], 1)

    def test_missing_price_does_not_remove_existing_row(self):
        self.sync(2)
        self.conn.execute("DELETE FROM sub_prices")
        plan = self.plan()
        self.assertFalse(plan["changes"])
        self.assertEqual(plan["skipped"][0]["reason"], "Pris saknas")

    def test_undo_with_reused_id_and_added_rows(self):
        self.sync(2, 3)
        self.call("PATCH", "subscriptions/1", end_date="2032-02-29")
        self.create(name="Provbok", start_date="2032-03-02")
        self.save(self.plan())
        self.assertEqual(self.items(3)[0]["label"], "Provbok")
        self.undo()
        self.assertEqual(self.items(3)[0]["label"], "Provfilm")
        old_id = self.items(3)[0]["id"]
        plan = self.plan()
        removal, = [c["key"] for c in plan["changes"] if not c["after"]]
        self.save(plan, [removal])
        add(self.conn, 2032, 6, "bill", "Ny", kr(500))
        self.assertEqual(self.items(6)[0]["id"], old_id)
        self.undo()
        self.assertEqual(self.items(6)[0]["label"], "Ny")
        self.assertEqual(self.items(3)[0]["label"], "Provfilm")

    @unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
    def test_mobile_select_and_undo(self):
        self.pause()
        errors = []
        with test_ui.sync_playwright() as pw:
            browser = pw.chromium.launch()
            p = browser.new_page(viewport={"width": 320, "height": 720})
            p.set_default_timeout(5000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto(self.base + "/")
            p.get_by_label("Användarnamn").fill("testare")
            p.get_by_label("Lösenord").fill(PASSWORD)
            p.get_by_role("button", name="Logga in").click()
            p.locator("nav").wait_for()
            p.goto(self.base + "/#/abonnemang/2032/1")
            p.get_by_role("button", name="Granska månadsrader (10)").click()
            d = p.locator("dialog").first
            self.assertTrue(d.get_by_role("button", name="Spara valda rader").is_disabled())
            d.get_by_role("checkbox").first.check()
            self.assertTrue(d.locator(".d-body").evaluate("el=>el.scrollWidth<=el.clientWidth+1"))
            d.get_by_role("button", name="Spara valda rader").click()
            p.get_by_role("button", name="Ångra månadsrader").click()
            self.assertFalse(self.items(3))
            self.assertTrue(self.items(4))
            d.get_by_role("button", name="Ångra ändring").click()
            p.get_by_role("button", name="Granska månadsrader (10)").wait_for()
            self.assertTrue(self.items(3))
            self.assertFalse(errors)
            browser.close()
