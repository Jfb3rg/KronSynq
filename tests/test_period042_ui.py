"""Byt betalningsperiod i webbläsaren med fiktiva prisuppgifter."""
import unittest

from app import calc
from tests import test_ui, test_subs041_ui
from tests.helpers import ServerMixin, kr


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class PeriodDialog(ServerMixin, unittest.TestCase):
    open = test_subs041_ui.SubscriptionViewTest.open

    def setUp(self):
        super().setUp()
        self.c.setup()
        self.pw = test_ui.sync_playwright().start()
        self.addCleanup(self.pw.stop)
        self.browser = self.pw.chromium.launch()
        self.addCleanup(self.browser.close)
        self.errors = []

    def edit(self, currency="SEK", changes=False):
        status, _, _ = self.c.req("POST", "/api/subscriptions",
                                  dict(name="Provfilm", cycle="month", start_date="2031-01-03",
                                       amount=kr(10), currency=currency))
        self.assertEqual(status, 200)
        if changes:
            self.c.req("POST", "/api/subscriptions/1/prices", dict(amount=kr(12), valid_from="2031-06-03"))
        calc.sync_subscriptions(self.conn, 2031, 3)
        p = self.open("abonnemang/2031/3")
        p.get_by_role("button", name="Ändra månadspost Provfilm").click()
        dlg = p.locator("dialog").first
        dlg.get_by_label("Hur ofta betalar du?").select_option("year")
        return p, dlg

    def test_select_price(self):
        p, dlg = self.edit(changes=True)
        change = dlg.get_by_role("checkbox", name="2031-06-03")
        test_ui.expect(change).not_to_be_checked()
        dlg.get_by_label("Budget", exact=True).fill("100")
        for width in (320, 390, 768, 1440):
            p.set_viewport_size(dict(width=width, height=850))
            for theme in ("light", "dark"):
                p.emulate_media(color_scheme=theme)
                change.scroll_into_view_if_needed()
                test_ui.expect(change).to_be_visible()
                self.assertTrue(dlg.evaluate("e=>e.scrollWidth<=e.clientWidth"))
                test_ui.shot(p, f"prisbyte-{width}-{theme}.png")
        change.check()
        dlg.get_by_role("button", name="Spara", exact=True).click()
        test_ui.expect(dlg).to_have_count(0)
        self.assertEqual([r[0] for r in self.conn.execute(
            "SELECT amount FROM sub_prices WHERE sub_id=2 ORDER BY valid_from")], [kr(100), kr(12)])
        self.assertEqual(self.errors, [])

    def test_cancel_then_confirm_currency(self):
        p, dlg = self.edit(currency="EUR")
        test_ui.expect(dlg).to_contain_text("10,00 EUR")
        dlg.get_by_label("Budget", exact=True).fill("900")
        save = dlg.get_by_role("button", name="Spara", exact=True)
        save.click()
        confirm = p.locator("dialog").last
        test_ui.expect(confirm).to_contain_text("fast pris i kronor")
        confirm.get_by_role("button", name="Avbryt").click()
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0], 1)
        save.click()
        confirm.get_by_role("button", name="Byt till kronor").click()
        test_ui.expect(dlg).to_have_count(0)
        self.assertEqual(tuple(self.conn.execute("SELECT amount,currency FROM sub_prices WHERE sub_id=2").fetchone()),
                         (kr(900), "SEK"))
        self.assertEqual(self.errors, [])
