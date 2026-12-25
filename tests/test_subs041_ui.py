"""Abonnemangsvyn i 0.4.1 med fiktiva uppgifter på isolerad server."""
import unittest

from tests import test_overview040, test_ui
from tests.helpers import ServerMixin, kr


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class SubscriptionViewTest(ServerMixin, unittest.TestCase):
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

    def test_messages_and_duplicate_guard(self):
        def create(**body):
            status, data, _ = self.c.req("POST", "/api/subscriptions", body)
            self.assertEqual(status, 200, data)
        create(name="Årsfilm", cycle="year", start_date="2030-01-10", notice_days=60, amount=kr(840))
        create(name="Musik", cycle="month", start_date="2031-04-05", amount=kr(89))
        sid = self.conn.execute("SELECT id FROM subscriptions WHERE name='Musik'").fetchone()[0]
        self.c.req("POST", f"/api/subscriptions/{sid}/prices", dict(valid_from="2031-09-01", amount=kr(149)))
        create(name="Tidning", cycle="month", start_date="2031-04-05", amount=kr(50))
        self.conn.execute("UPDATE sub_prices SET valid_from='2032-02-01' WHERE amount=?", (kr(50),))
        p = self.open("abonnemang/2031/12")
        rows = p.locator(".sub-schedules tbody tr")
        test_ui.expect(rows.filter(has_text="Årsfilm")).to_contain_text(
            "Fristen för förnyelsen 2032-01-10 gick ut 2031-11-11")
        test_ui.expect(rows.filter(has_text="Tidning")).to_contain_text("pris saknas")
        test_ui.expect(p.locator(".hero .tile").nth(1)).to_contain_text("9 utan känt belopp ingår inte")
        self.fits(p)
        p.set_viewport_size(dict(width=1440, height=850))
        rows.filter(has_text="Musik").get_by_role("button", name="Ändra").click()
        dlg = p.locator("dialog")
        test_ui.expect(dlg.get_by_text("startpris", exact=True)).to_have_count(1)
        test_ui.expect(dlg.get_by_role("button", name="Ta bort priset från")).to_have_count(1)
        dlg.get_by_label("Namn").fill("årsfilm")
        self.assertEqual(self.errors, [])
        dlg.get_by_role("button", name="Spara", exact=True).click()
        test_ui.expect(dlg.get_by_role("alert")).to_contain_text("eget namn")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM subscriptions WHERE name='Musik'").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
