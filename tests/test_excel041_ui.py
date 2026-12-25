"""Kodgranskningens Excel-fynd i webbläsaren. Alla namn och belopp är påhittade."""
import unittest

import openpyxl

from app import db, xlsx_export
from app.xlsx_util import save_with_cache
from tests import test_forms040, test_ui
from tests.helpers import kr

expect = test_ui.expect
SMALL = {"B4": "Lön", "C4": 30000, "B20": "Levnadsbudget", "C20": 0}


def book(extra=None, **sheets):
    wb = openpyxl.Workbook()
    wb.active.title = "1"
    for name, cells in {"1": {**SMALL, **(extra or {})}, **sheets}.items():
        ws = wb[name] if name in wb.sheetnames else wb.create_sheet(name)
        for ref, value in cells.items():
            ws[ref] = value
    return save_with_cache(wb)


class Browser(unittest.TestCase):
    setUp, tearDown, go, button, fits, choose_file = (
        getattr(test_forms040.Browser, n) for n in ("setUp", "tearDown", "go", "button", "fits", "choose_file"))

    def add(self, kind, label, budget, month=1, **kw):
        mid = db.get_or_create_month(self.ui.conn, 2025, month)[0]
        values = {"month_id": mid, "kind": kind, "label": label, "budget": budget, **kw}
        self.ui.conn.execute(f"INSERT INTO items({','.join(values)}) VALUES({','.join('?' * len(values))})", list(values.values()))
        return mid

    def one(self, sql, *args):
        return self.ui.conn.execute(sql, args).fetchone()

    def left(self, text):
        expect(self.p.locator("#imp-left")).to_contain_text(text)

    def everywhere(self, name, target=None):
        for width in (320, 390, 768, 1440):
            self.p.set_viewport_size({"width": width, "height": 844})
            for theme in ("light", "dark"):
                self.p.emulate_media(color_scheme=theme)
                self.fits()
                if target:
                    body = self.p.locator(target)
                    self.assertTrue(body.evaluate("e => e.scrollWidth <= e.clientWidth"), (name, width))
                test_ui.shot(self.p, f"{name}-{width}-{theme}.png")

    def test_file_without_questions_never_shows_null(self):
        self.go("import")
        self.choose_file(book())
        self.left("Inga beslut återstår. Filen gav inga frågor.")
        self.assertNotIn("null", self.p.locator("#main, main").first.inner_text())

    def test_new_loss_requires_new_confirmation(self):
        self.add("bill", "Veterinär", kr(200))
        self.go("import")
        self.choose_file(book({"G14": "Veterinär", "H14": 200}))
        self.p.get_by_label("Januari (", exact=False).select_option("replace")
        choice = self.p.locator("[data-type=review] select")
        confirm = self.p.locator("[data-type=replace_loss] select")
        expect(confirm).to_have_count(0)
        choice.select_option("ignore")
        expect(confirm).to_have_value("stop")
        confirm.select_option("accept")
        self.left("Inga beslut återstår")
        choice.select_option("bill")
        expect(confirm).to_have_count(0)
        choice.select_option("ignore")
        expect(confirm).to_have_value("stop")
        self.left("1 beslut återstår")

    def test_replace_shows_every_loss_and_undo_reports(self):
        p = self.p
        mid = self.add("bill", "Hyra", kr(8000), actual=kr(8100), paid=1, note="Egen notering")
        self.add("bill", "Egen post", kr(300))
        self.ui.conn.execute("INSERT INTO meta VALUES(?,'done')", (f"month-status-{mid}",))
        self.go("import")
        self.choose_file(book({"G2": "Hyra", "H2": 8000}))
        p.get_by_label("Januari (", exact=False).select_option("replace")
        diff = p.locator("[data-replace='1']")
        for text in ("1 försvinner, 1 ändras, 1 läggs till", "Egen post", "Betalmarkeringen försvinner", "Egen notering", "Statusen Klar tas bort"):
            expect(diff).to_contain_text(text)
        self.left("1 beslut återstår")
        self.everywhere("ersatt", "[data-replace='1'] .tablewrap")
        self.button("Importera").click()
        expect(p.locator("[data-type=replace_loss] select")).to_be_focused()
        p.locator("[data-type=replace_loss] select").select_option("accept")
        self.left("Inga beslut återstår")
        with p.expect_response("**/api/import/commit") as got:
            self.button("Importera").click()
        self.assertTrue(got.value.ok)
        self.assertIsNone(self.one("SELECT 1 FROM items WHERE label='Egen post'"))
        self.ui.errors.clear()  # webbläsaren loggar det väntade 400-svaret
        self.undo()
        expect(p.get_by_text("ångrad", exact=True)).to_be_visible()
        self.assertEqual(self.one("SELECT actual,paid FROM items WHERE label='Hyra'")[:], (kr(8100), 1))
        self.assertEqual(self.one("SELECT value FROM meta WHERE key=?", f"month-status-{mid}")[0], "done")

    def undo(self):
        self.button("Ångra").click()
        self.p.get_by_role("dialog", name="Ångra import").get_by_role("button", name="Ångra import").click()

    def test_undo_reports_what_was_kept_and_removed(self):
        p = self.p
        self.go("import")
        self.choose_file(book({"B2": "Brutto", "C2": 40000}))
        self.button("Importera").click()
        expect(self.button("Ångra")).to_be_visible()
        self.add("bill", "Senare post", kr(50))
        self.undo()
        dlg = p.get_by_role("dialog", name="Efter ångrad import")
        for text in ("Senare post", "Egen post", "bruttolön 40 000", "togs bort"):
            expect(dlg).to_contain_text(text)
        self.everywhere("angrad", "dialog .d-body")
        self.assertEqual([r[0] for r in self.ui.conn.execute("SELECT label FROM items")], ["Senare post"])
        self.assertEqual(self.one("SELECT gross FROM months")[0], 0)
        dlg.get_by_role("button", name="Stäng").last.click()
        self.button("Visa vad som behölls").click()
        expect(dlg).to_be_visible()

    def test_year_unknown_amount_and_month_field_are_chosen(self):
        p = self.p
        self.add("net_salary", "Lön", kr(30000))
        with db.tx(self.ui.conn):
            data, _ = xlsx_export.build_with_warnings(self.ui.conn, 2025)
        self.go("import")
        self.choose_file(data, "2026")
        expect(p.locator("#imp-year")).to_have_text("Filens år 2025. Läses in i 2026.")
        p.locator("[data-type=year_mismatch] select").select_option("accept")
        self.left("Inga beslut återstår")
        self.choose_file(book({"C20": "vet ej", "B2": "Brutto", "C2": 40000}))
        p.get_by_label("Januari (", exact=False).select_option("merge")
        self.left("1 beslut återstår")
        expect(p.locator("[data-type=merge_field]")).to_contain_text("bruttolön")
        p.locator("[data-type=merge_field] select").select_option("file")
        self.left("Inga beslut återstår")
        p.get_by_label("Januari (", exact=False).select_option("replace")
        expect(p.locator("[data-type=unknown_value]")).to_contain_text("levnadsbudget")
        p.locator("#imp-months > summary").click()
        expect(p.locator("#imp-months")).to_contain_text("levnad okänt")
        self.everywhere("okant")

    def map_cell(self, ref="A1"):
        self.button(f"Mappa {ref}").click()
        return self.p.get_by_role("dialog", name="Mappa cell manuellt")

    def save(self, dlg, ok=True):
        if not ok:
            dlg.get_by_role("button", name="Skapa post").click()
            return None
        with self.p.expect_response("**/api/items") as got:
            dlg.get_by_role("button", name="Skapa post").click()
        self.assertTrue(got.value.ok, got.value.text())
        expect(dlg).to_have_count(0)
        return dict(self.one("SELECT * FROM items ORDER BY id DESC LIMIT 1"))

    def test_mapping_asks_for_account_and_loan(self):
        p, conn = self.p, self.ui.conn
        tax, transport = (db.reserve_id(conn, x) for x in ("tax", "transport"))
        conn.execute("INSERT INTO accounts(name,kind) VALUES('Buffert','savings')")
        saving = self.one("SELECT id FROM accounts WHERE name='Buffert'")[0]
        conn.execute("INSERT INTO debts(name) VALUES('Billån')")
        loan = self.one("SELECT id FROM debts WHERE name='Billån'")[0]
        self.go("import")
        self.choose_file(book(Blad2={"A1": 8.165, "A2": -8.165}))
        self.button("Importera").click()
        self.button("Blad2").first.click()
        before = self.one("SELECT COUNT(*) FROM items")[0]
        dlg = self.map_cell()
        expect(dlg.get_by_label("Belopp")).to_have_value("8,17")
        dlg.get_by_label("Typ").select_option("reserve_alloc")
        expect(dlg.get_by_role("combobox", name="Reserv", exact=True)).to_have_value("")
        self.save(dlg, ok=False)
        expect(dlg.get_by_role("combobox", name="Reserv", exact=True)).to_be_focused()
        self.assertEqual(self.one("SELECT COUNT(*) FROM items")[0], before)
        self.everywhere("mappa", "dialog:has(.map-links) .d-body")
        dlg.get_by_role("combobox", name="Reserv", exact=True).select_option(str(transport))
        item = self.save(dlg)
        self.assertEqual((item["kind"], item["account_id"], item["budget"]), ("reserve_alloc", transport, 817))

        def reopen():
            if not self.button("Mappa A1").count():
                self.button("Blad2").first.click()
            return self.map_cell()
        dlg = reopen()
        dlg.get_by_label("Typ").select_option("reserve_payment")
        dlg.get_by_role("combobox", name="Reserv", exact=True).select_option(str(tax))
        self.save(dlg, ok=False)
        dlg.get_by_label("Betalningen gäller").select_option("lenses")
        item = self.save(dlg)
        self.assertEqual((item["account_id"], item["payment_class"]), (tax, "lenses"))
        dlg = reopen()
        dlg.get_by_label("Typ").select_option("savings_transfer")
        dlg.get_by_role("combobox", name="Konto", exact=True).select_option(str(saving))
        self.assertEqual(self.save(dlg)["account_id"], saving)
        dlg = reopen()
        dlg.get_by_label("Typ").select_option("debt_payment")
        self.save(dlg, ok=False)
        dlg.get_by_role("combobox", name="Lån", exact=True).select_option(str(loan))
        dlg.get_by_label("Amortering (valfritt)").fill("5")
        self.save(dlg, ok=False)
        expect(dlg).to_be_visible()
        dlg.get_by_label("Ränta (valfritt)").fill("3,17")
        item = self.save(dlg)
        self.assertEqual((item["debt_id"], item["amort"], item["interest"]), (loan, 500, 317))


if __name__ == "__main__":
    unittest.main()
