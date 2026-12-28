"""Arbetsflöden i 1.0.8. Fiktiva poster i isolerad Chromium."""
import unittest
from unittest.mock import patch

from app import calc, db
from tests import test_ui
from tests.helpers import kr
from tests.test_calc import add
from tests.test_subscriptions105 import schedule

expect = getattr(test_ui, "expect", None)


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class Usability(unittest.TestCase):
    def setUp(self):
        ui = self.ui = test_ui.UiTest()
        ui.setUp()
        self.addCleanup(ui.tearDown)
        ui.c.setup()
        self.c = ui.conn
        self.p = ui.page(1440, 900)
        self.p.set_default_timeout(4500)
        self.p.context.add_cookies([dict(name=k.name, value=k.value, url=ui.base) for k in ui.c.jar])
        db.get_or_create_month(self.c, 2031, 1)
        self.enterContext(patch("app.calc.iso_today", return_value="2031-01-15"))

    def tearDown(self):
        self.assertEqual(self.ui.errors, [])

    def go(self, path="manad/2031/1", width=1440):
        self.p.set_viewport_size(dict(width=width, height=844))
        self.p.goto(self.ui.base + "/#/" + path)
        self.p.locator("#main h1").first.wait_for()

    def button(self, name):
        return self.p.get_by_role("button", name=name, exact=True)

    def new(self, kind, name):
        self.button("+ Ny post").click()
        dialog = self.p.locator("dialog")
        dialog.get_by_label("Benämning").fill(name)
        dialog.get_by_role("combobox", name="Typ", exact=True).select_option(kind)
        return dialog

    def test_explicit_loan(self):
        debt = self.c.execute("INSERT INTO debts(name,opening) VALUES('Provlån',?)", (kr(3000),)).lastrowid
        self.go()
        for linked in (False, True):
            dialog = self.new("debt_payment", "Kopplad" if linked else "Fristående")
            dialog.get_by_label("Amortering").fill("710")
            dialog.get_by_label("Ränta").fill("90")
            dialog.get_by_label("Betald", exact=True).check()
            dialog.get_by_role("button", name="Lägg till", exact=True).click()
            expect(self.p.locator("dialog").last).to_contain_text("minskar inget skuldsaldo")
            if linked:
                self.button("Välj skuld").click()
                expect(dialog.get_by_role("combobox", name="Skuld", exact=True)).to_be_focused()
                dialog.get_by_role("combobox", name="Skuld", exact=True).select_option(str(debt))
                dialog.get_by_role("button", name="Lägg till", exact=True).click()
            else:
                self.button("Spara utan koppling").click()
            expect(dialog).to_have_count(0)
            expect(self.p.locator("#tot-loans")).to_have_text("1 600,00 kr" if linked else "800,00 kr")
            self.assertEqual(calc.debt_ledger(self.c, debt)["actual_balance"], kr(2290 if linked else 3000))
        expect(self.p.locator("table.items").get_by_text("Utan skuldkoppling")).to_have_count(1)

    def test_reserve_requires_choice(self):
        tax = db.reserve_id(self.c, "tax")
        self.c.execute("UPDATE accounts SET opening=? WHERE id=?", (kr(600), tax))
        home = self.c.execute("INSERT INTO accounts(name,kind,purpose,opening) VALUES('Provhus','reserve','other',?)",
                              (kr(500),)).lastrowid
        self.go()
        for kind in ("reserve_alloc", "reserve_payment"):
            dialog = self.new(kind, "Test")
            sel = dialog.get_by_label("Konto / reserv")
            expect(sel).to_have_value("")
            dialog.get_by_label("Budget", exact=True).fill("90")
            submit = dialog.get_by_role("button", name="Lägg till", exact=True)
            submit.click()
            expect(dialog.locator(".dialog-error")).to_contain_text("Välj en reserv")
            if kind == "reserve_alloc":
                dialog.get_by_role("button", name="Avbryt").click()
                continue
            sel.select_option(str(home))
            dialog.get_by_label("Betald", exact=True).check()
            submit.click()
            expect(dialog).to_have_count(0)
        self.assertEqual(calc.account_ledger(self.c, home)["actual_balance"], kr(410))
        self.assertEqual(calc.account_ledger(self.c, tax)["actual_balance"], kr(600))

    def test_payment_filters_and_focus(self):
        for label in ("Provhyra", "Provel"):
            add(self.c, 2031, 1, "bill", label, kr(490))
        add(self.c, 2031, 1, "autogiro", "Automatisk", kr(43))
        add(self.c, 2031, 1, "autogiro", "Senare", kr(48), due_date="2031-01-16")
        add(self.c, 2031, 1, "autogiro", "Avläst", kr(23), actual=kr(22))
        self.go()
        expect(self.button("1 av 3 betalda")).to_be_visible()
        for label, amount in [("Kommande autogiro (1)", "48"), ("1 autogiro medräknat", "43"), ("Betalda", "22")]:
            self.button(label).press("Enter")
            expect(self.button(label)).to_be_focused()
            expect(self.p.locator(".filter-total")).to_contain_text(amount + ",00 kr")
        self.button("Obetalda").press("Enter")
        expect(self.button("Obetalda")).to_be_focused()
        boxes = self.p.locator("table.items input[type=checkbox]")
        expect(boxes).to_have_count(2)
        boxes.first.press("Space")
        expect(boxes).to_have_count(1)
        expect(boxes).to_be_focused()
        self.assertTrue(boxes.evaluate("e=>e.getBoundingClientRect().top>document.querySelector('header').getBoundingClientRect().bottom"))
        self.p.keyboard.press("Space")
        expect(self.button("Visa alla poster")).to_be_focused()
        expect(self.button("3 av 3 betalda")).to_be_visible()
        expect(self.button("1 autogiro medräknat")).to_be_visible()

    def test_mobile_and_savings(self):
        add(self.c, 2031, 1, "savings_transfer", "Provspar", kr(60), method="autogiro")
        add(self.c, 2031, 1, "bill", "Engångsköp", kr(22), recurring=0)
        self.go(width=320)
        p = self.p
        expect(p.locator(".layout-choice")).to_be_hidden()
        expect(p.locator(".mlist .badge").filter(has_text="Engång")).to_be_visible()
        expect(p.get_by_text("Visa obetalda", exact=True)).to_be_visible()
        p.locator(".overview-grid summary").click()
        expect(self.button("Visa formel: Varav lån")).to_be_visible()
        self.button("Månadsval").click()
        self.assertNotIn("null", p.locator("dialog").inner_text())
        self.button("Rensa månad").click()
        p.locator("dialog select").select_option("delete")
        expect(p.locator("dialog")).to_contain_text("ångra rensningen")
        self.button("Avbryt").click()
        self.go("inkomster/2031/1", 320)
        expect(p.locator(".copy-next")).to_contain_text("Kopiera hela månaden", use_inner_text=True)
        self.go("konton/2031/1", 390)
        self.button("Välj sparkonto · Ändra sparande för Provspar").click()
        expect(p.locator("dialog select").first).to_be_focused()
        expect(p.locator("dialog")).to_contain_text("januari 2031")
        self.button("+ Nytt ISK").click()
        p.get_by_label("Namn på nytt sparkonto").fill("Testfond")
        self.button("Ändra hela raden").click()
        expect(p.get_by_label("Namn på nytt sparkonto")).to_have_value("Testfond")
        self.button("Spara").click()
        expect(p.locator(".saving-row")).to_contain_text("Till Testfond")
        expect(p.locator(".hero .tile").nth(1)).to_contain_text("Sparkonton, reserver och ISK")
        expect(p.locator(".hero .tile").nth(1)).to_contain_text("okända saldon")

    def test_end_or_remove_schedule(self):
        sid = schedule(self.c, "Provfilm")
        calc.sync_subscriptions(self.c, 2031, 1)
        self.go(width=390)
        self.p.locator(".mlist").get_by_role("link", name="Styrs av schema").click()
        p = self.p
        edit = p.locator(".sub-schedules tr").filter(has_text="Provfilm").get_by_role("button", name="Ändra", exact=True)
        edit.click()
        self.button("Ta bort betalningsschema").click()
        confirm = p.locator("dialog").last
        expect(confirm).to_contain_text("Provfilm")
        expect(confirm).to_contain_text("prishistoriken")
        confirm.get_by_role("button", name="Avsluta från datum").click()
        last = p.get_by_label("Sista giltighetsdag")
        expect(last).to_be_focused()
        last.fill("2031-01-31")
        self.button("Spara").click()
        expect(p.locator("dialog")).to_have_count(0)
        self.assertEqual(self.c.execute("SELECT end_date FROM subscriptions WHERE id=?", (sid,)).fetchone()[0], "2031-01-31")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM sub_prices").fetchone()[0], 1)
        edit.click()
        self.button("Ta bort betalningsschema").click()
        self.button("Ta bort permanent").click()
        expect(p.locator("dialog")).to_have_count(0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM sub_prices").fetchone()[0], 0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM items WHERE label='Provfilm'").fetchone()[0], 1)
