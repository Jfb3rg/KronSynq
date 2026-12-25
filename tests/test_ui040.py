"""Webbläsarprov för gränssnittets gemensamma flöden med fiktiva poster."""
import unittest
from tests import test_ui
from tests.test_calc import add
from tests.helpers import kr


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class MonthReview(unittest.TestCase):
    def setUp(self):
        self.ui = test_ui.UiTest()
        self.ui.setUp()
        self.addCleanup(self.ui.tearDown)
        self.ui.c.setup()
        c = self.ui.conn
        add(c, 2034, 3, "bill", "Testavgift", kr(82), method="manuell")
        add(c, 2034, 4, "net_salary", "Testlön", kr(8300))
        add(c, 2034, 4, "bill", "Hyra", kr(52))
        self.p = self.ui.page(1440, 900)
        self.p.set_default_timeout(5000)
        self.p.context.add_cookies([dict(name=k.name, value=k.value, url=self.ui.base) for k in self.ui.c.jar])
        self.go("manad/2034/3")
        test_ui.expect(self.p.get_by_label("Budget Testavgift")).to_be_visible()

    def go(self, path):
        self.p.goto(self.ui.base+"/#/"+path)

    def button(self, name):
        return self.p.get_by_role("button", name=name, exact=True)

    def test_paid_and_remaining(self):
        p = self.p
        expect = test_ui.expect
        amount = p.get_by_label("Utfall Testavgift")
        amount.fill("84")
        amount.press("Enter")
        expect(p.locator("#save-status")).to_have_text("Sparat")
        expect(p.locator(".hero")).to_contain_text("Underskott")
        for theme in ("light", "dark"):
            p.emulate_media(color_scheme=theme)
            self.assertTrue(p.locator(".hero .tile:nth-child(2) .neg").evaluate(
                "e=>getComputedStyle(e).color===(()=>{const probe=document.createElement('span');probe.style.color='var(--bad)';e.append(probe);const value=getComputedStyle(probe).color;probe.remove();return value;})()"))
            test_ui.shot(p, "underskott-"+theme+".png")
        self.button("Kassaflöde").click()
        row = p.locator("table.flow tbody tr").filter(has_text="Utbetalningar")
        expect(row.locator("td").first).to_contain_text("0,00 kr")
        expect(row.locator("td").nth(1)).to_contain_text("84,00 kr")
        self.button("Månadsval").click()
        expect(self.button("Rensa månad")).to_be_visible()
        p.keyboard.press("Escape")
        self.button("Budget").click()
        p.locator(".hero .amount-link").click()
        expect(self.button("Obetalda")).to_have_attribute("aria-pressed", "true")
        p.get_by_role("checkbox", name="Betald: Testavgift").click()
        expect(self.button("Visa alla poster")).to_be_visible()
        self.button("Kassaflöde").click()
        expect(row.locator("td").first).to_contain_text("84,00 kr")
        expect(row.locator("td").nth(1)).to_contain_text("0,00 kr")
        self.assertEqual(self.ui.errors, [])

    def test_discard_guard_and_income_link(self):
        p = self.p
        self.button("Ändra Testavgift").click()
        name = p.locator("dialog").get_by_label("Benämning")
        name.fill("Ändrad")
        p.keyboard.press("Escape")
        guard = p.get_by_role("dialog", name="Osparade ändringar")
        guard.get_by_role("button", name="Avbryt").click()
        test_ui.expect(name).to_have_value("Ändrad")
        self.button("Stäng").click()
        guard.get_by_role("button", name="Stäng utan att spara").click()
        test_ui.expect(p.locator("dialog")).to_have_count(0)
        test_ui.expect(p.get_by_label("Budget Testavgift")).to_be_visible()
        self.go("inkomster/2034/4")
        p.get_by_role("button", name="Gå till löneraden").click()
        test_ui.expect(p.get_by_label("Budget Testlön")).to_be_focused()
        test_ui.expect(p.locator(".c-meth option[value=kreditkort]")).to_have_count(0)
        self.button("Månadsval").click()
        test_ui.expect(self.button("Rensa månad")).to_be_visible()
        self.assertEqual(self.ui.errors, [])

    def test_year_to_row_after_cash_and_filters(self):
        p = self.p
        self.button("Betalda").click()
        self.button("Nästa månad").click()
        test_ui.expect(p.get_by_label("Budget Hyra")).to_be_visible()
        self.button("Fäll ihop alla").click()
        self.button("Betalda").click()
        self.button("Kassaflöde").click()
        self.go("ar/2034")
        row = p.locator(".year-table tr").filter(has=p.get_by_text("Fasta räkningar", exact=True))
        row.locator(".year-total").press("Enter")
        self.button("Öppna Hyra i april 2034").press("Enter")
        test_ui.expect(p.locator("tr.found-row")).to_be_focused()
        test_ui.expect(p.get_by_label("Budget Hyra")).to_be_visible()
        test_ui.expect(self.button("Alla")).to_have_attribute("aria-pressed", "true")
        self.assertEqual(self.ui.errors, [])
