"""Flikar och kontoskydd. Samtliga betalningar och konton är fiktiva."""
import unittest
from pathlib import Path

from app import backup, calc, db
from tests import test_ui
from tests.helpers import PASSWORD, ServerMixin, kr
from tests.test_calc import add
from tests.test_excel041 import Base041


class Groups(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def call(self, verb, path, status=200, **values):
        code, result, _ = self.c.req(verb, "/api/"+path, values or None)
        self.assertEqual(code, status, result if code != status else "")
        return result

    def test_edit_copy_undo_and_restart(self):
        iid = add(self.conn, 2031, 1, "card_sub", "Ljud", kr(42), method="kort")
        initial = self.call("GET", "month/2031/1")
        self.call("PATCH", f"items/{iid}", 400, payment_group="x"*41)
        row = self.call("PATCH", f"items/{iid}", payment_group="  Kort A ")
        self.assertEqual(row["summary"], initial["summary"])
        self.assertEqual(row["tab_totals"], {"name:kort a":kr(42)})
        old = self.call("POST", "month/2031/1/undo-change", token=row["last_change"]["token"])
        self.assertEqual(old["tab_totals"], {"method:kort":kr(42)})
        self.call("PATCH", f"items/{iid}", payment_group="Kort B")
        calc.copy_month(self.conn, (2031, 1), (2031, 2))
        copied = self.call("GET", "month/2031/2")["items"][0]
        self.assertEqual(copied["payment_group"], "Kort B")
        self.call("PATCH", "items/"+str(copied["id"]), payment_group="Kort C")
        self.assertEqual(self.call("GET", "month/2031/1")["items"][0]["payment_group"], "Kort B")
        db.get_or_create_month(self.conn, 2031, 4)
        entry = self.call("GET", "month/2031/4")["restart"][0]
        restarted = self.call("POST", "month/2031/4/restart-sub", revision=entry["revision"], budget=kr(51))
        self.assertEqual(restarted["items"][0]["payment_group"], "Kort C")

    def test_schedule_and_automatic_debit(self):
        self.call("POST", "subscriptions", name="Tidning", cycle="year", start_date="2031-02-05",
                  amount=kr(77), method="autogiro", kind="autogiro", payment_group="Konto 3")
        self.assertEqual(calc.sync_subscriptions(self.conn, 2031, 2), 1)
        self.assertEqual(calc.sync_subscriptions(self.conn, 2031, 2), 0)
        self.assertEqual(calc.sync_subscriptions(self.conn, 2031, 3), 0)
        row = self.call("GET", "month/2031/2")
        self.assertEqual(row["tab_totals"], {"name:konto 3":kr(77)})
        self.assertEqual(row["summary"]["bills"]["subs"], 0)
        self.assertEqual(row["items"][0]["method"], "autogiro")
        self.assertEqual(self.call("GET", "month/2031/3")["tab_totals"], {})

    def test_upgrade_preserves_undo(self):
        iid = add(self.conn, 2031, 1, "card_sub", "Film", kr(45))
        self.call("GET", "month/2031/1")
        self.call("PATCH", f"items/{iid}", budget=kr(38))
        self.conn.execute("ALTER TABLE items DROP COLUMN payment_group")
        self.conn.execute("ALTER TABLE subscriptions DROP COLUMN payment_group")
        db.init_db()
        db.init_db()
        copies = list(Path(backup.backup_dir()).glob("*forebetalgrupper*.sqlite"))
        self.assertEqual(len(copies), 1)
        self.assertIsNone(backup.validate_file(copies[0]))
        change = self.call("GET", "month/2031/1")["last_change"]
        data = self.call("POST", "month/2031/1/undo-change", token=change["token"])
        self.assertEqual(data["items"][0]["budget"], kr(45))

    def test_empty_bank_and_history(self):
        aid = self.conn.execute("INSERT INTO accounts(name,kind) VALUES('Extra','bank')").lastrowid
        sid = self.conn.execute("INSERT INTO accounts(name,kind) VALUES('Spar','savings')").lastrowid
        rows = {r["id"]:r for r in self.call("GET", "accounts?year=2031")["accounts"]}
        self.assertTrue(rows[aid]["structure_locked"])
        self.assertFalse(rows[aid]["archive_reason"])
        self.assertIn("lönekonto", rows[1]["archive_reason"])
        self.call("DELETE", "accounts/1?year=2031&empty_only=1", 409)
        self.call("DELETE", f"accounts/{aid}?year=2031&empty_only=1")
        self.assertFalse(self.conn.execute("SELECT 1 FROM accounts WHERE id=?", (aid,)).fetchone())
        add(self.conn, 2030, 1, "savings_transfer", "Prov", kr(33), account_id=sid)
        self.call("DELETE", f"accounts/{sid}?year=2031&empty_only=1", 409)
        self.assertEqual(self.conn.execute("SELECT archived FROM accounts WHERE id=?", (sid,)).fetchone()[0], 0)

    @unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
    def test_browser(self):
        for label, method, group, amount in (("Ljud", "kort", "Kort A", 15), ("Film", "kort", "Kort B", 21),
                                              ("Sport", "autogiro", "Konto 3", 32), ("Nyheter", "kort", None, 7)):
            add(self.conn, 2031, 2, "card_sub", label, kr(amount), method=method, payment_group=group)
        self.call("POST", "subscriptions", name="Tidning", cycle="year", start_date="2031-02-05",
                  amount=kr(77), method="autogiro", kind="autogiro", payment_group="Konto 3")
        calc.sync_subscriptions(self.conn, 2031, 2)
        self.conn.execute("INSERT INTO accounts(name,kind) VALUES('Extra','bank')")
        with test_ui.sync_playwright() as driver:
            browser = driver.chromium.launch()
            p = browser.new_page(viewport={"width":320,"height":780})
            p.set_default_timeout(7000)
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto(self.base+"/")
            p.get_by_label("Användarnamn").fill("testare")
            p.get_by_label("Lösenord").fill(PASSWORD)
            p.get_by_role("button", name="Logga in").click()
            p.locator("nav").wait_for()
            p.goto(self.base+"/#/abonnemang/2031/2")
            tabs = p.locator(".payment-tabs")
            month = p.locator(".month-subs")
            def tab(label):
                tabs.get_by_role("button", name=label, exact=True).click()
            for width in (320, 390, 768, 1440):
                p.set_viewport_size({"width":width,"height":800})
                tab("Kort A")
                test_ui.expect(month.locator("li")).to_have_count(1)
                test_ui.expect(month).to_contain_text("Ljud")
                test_ui.expect(p.locator(".sub-schedules")).to_be_hidden()
                self.assertFalse(p.evaluate("document.documentElement.scrollWidth>innerWidth"))
                tab("Konto 3")
                test_ui.expect(month.locator("li")).to_have_count(2)
                test_ui.expect(month.locator(".card-head")).to_contain_text("109,00 kr")
                test_ui.expect(p.locator(".sub-schedules")).to_be_visible()
                tab("Alla")
                test_ui.expect(month.locator(".card-head")).to_contain_text("75,00 kr")
            tab("Kort")
            month.get_by_role("button", name="Ändra månadspost Nyheter").click()
            dialog = p.locator("dialog").last
            dialog.get_by_label("Flik för konto eller kort").fill("Kort B")
            dialog.get_by_role("button", name="Spara", exact=True).click()
            test_ui.expect(tabs.get_by_role("button", name="Kort", exact=True)).to_have_count(0)
            tab("Kort B")
            test_ui.expect(month.locator("li")).to_have_count(2)
            test_ui.expect(month.locator(".card-head")).to_contain_text("28,00 kr")
            p.goto(self.base+"/#/konton/2031/2")
            remove = p.get_by_role("button", name="Ta bort Extra")
            remove.click()
            dialog.get_by_role("button", name="Avbryt").click()
            remove.click()
            dialog.get_by_role("button", name="Ta bort").click()
            test_ui.expect(remove).to_have_count(0)
            test_ui.expect(p.get_by_role("button", name="Arkivera Lönekonto")).to_be_visible()
            self.assertFalse(errors)
            browser.close()

class ExcelGroups(Base041):
    def test_roundtrip_including_parts(self):
        for i in range(32):
            self.add("card_sub", f"Tjänst {i}", kr(50+i), method="kort", payment_group=f"Kort {i}")
        self.add("autogiro", "Tidning", kr(22), method="autogiro", payment_group="Konto A")
        self.add("bill", "Bok", kr(11), payment_group="=Test")
        preview = self.preview(self.export(), 2030)
        self.commit(preview, self.choices(preview, year_mismatch="accept"))
        def names(year):
            return {i["label"]:i["payment_group"] for i in self.items(year) if i["kind"] in ("bill","autogiro","card_sub")}
        self.assertEqual(names(2025), names(2030))
