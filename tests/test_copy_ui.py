"""Webbläsarprov: kopiera en månad till nästa, även när nästa månad redan finns.

Alla uppgifter är fiktiva och skapas i provet. Hoppas över om Playwright saknas.
"""
import re
import unittest

from app import calc
from tests.helpers import ServerMixin, kr

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

DEC, JAN = (2027, 12), (2028, 1)


@unittest.skipIf(sync_playwright is None, "Playwright saknas")
class CopyUiTest(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.pw = sync_playwright().start()
        self.addCleanup(self.pw.stop)
        self.browser = self.pw.chromium.launch()
        self.addCleanup(self.browser.close)
        self.errors = []
        # November och december har samma poster men olika belopp, så att fel källa syns.
        for month, extra in ((11, 1), (12, 0)):
            for kind, label, budget in (("net_salary", "Provlön", 30000), ("bill", "Provhyra", 8000),
                                        ("bill", "Provel", 500), ("card_sub", "Provgym", 300)):
                self.post("items", year=2027, month=month, kind=kind, label=label, budget=kr(budget + extra),
                          actual=kr(budget), paid=kind != "net_salary", due_date=f"2027-{month}-28")

    def post(self, path, **body):
        status, data, _ = self.c.req("POST", "/api/" + path, body)
        self.assertEqual(status, 200, data)
        return data

    def items(self, ym):
        return calc.load_month(self.conn, *ym)[1]

    def existing_january(self):
        """Januari skapas från december och ändras sedan för hand."""
        src = {"year": 2027, "month": 12, "mode": "full"}
        plan = self.post("month/2028/1/preview", **src)
        self.post("month/2028/1/apply", revision=plan["revision"], **src)
        for item in self.items(JAN):
            path = f"/api/items/{item['id']}"
            if item["label"] in ("Provlön", "Provgym"):
                status, data, _ = self.c.req("DELETE", path)
            elif item["label"] == "Provhyra":
                status, data, _ = self.c.req("PATCH", path, {"budget": kr(8700)})
            else:  # Nytt namn och betald i målet. Kopplingen till december finns kvar.
                status, data, _ = self.c.req("PATCH", path, {"label": "Provel nytt avtal", "paid": True, "actual": kr(612)})
            self.assertEqual(status, 200, data)
        self.post("items", year=2028, month=1, kind="bill", label="Endast januari", budget=kr(99))

    def open_month(self, ym, width=1440):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900}, locale="sv-SE")
        p = ctx.new_page()
        p.set_default_timeout(6000)
        p.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        # Inloggningen sker via API. Webbläsaren får den isolerade testserverns sessionskaka.
        ctx.add_cookies([{"name": k.name, "value": k.value, "url": self.base} for k in self.c.jar])
        p.goto(f"{self.base}/#/manad/{ym[0]}/{ym[1]}")
        return p

    def open_copy(self, p, name):
        p.get_by_role("button", name=re.compile(rf"^Kopiera till {name}\b")).click()
        return p.locator("dialog")

    def assert_period(self, p, title, year, month_label):
        expect(p.locator("h1.label")).to_have_text(title)
        expect(p.get_by_label("Välj år", exact=True)).to_have_value(year)
        current = p.locator(".months button[aria-current=date]")
        expect(current).to_have_count(1)
        expect(current).to_have_attribute("aria-label", re.compile("^" + month_label))

    def test_undo_forward_reset_and_delete(self):
        from tests.helpers import PASSWORD
        from tests.test_ui import shot
        p = self.open_month(DEC)
        dialog = self.open_copy(p, "januari")
        dialog.get_by_label("Hela nästa år (2028)").check()
        dialog.get_by_role("button", name="Skapa 12 månader").click()
        self.assert_period(p, "Januari 2028", "2028", "Januari")
        budget = p.get_by_label("Budget Provhyra", exact=True)
        budget.fill("8400")
        budget.press("Enter")
        p.get_by_role("button", name="Ändra framåt…").click()
        p.get_by_role("button", name="Spara framåt").click()
        undo = p.get_by_role("button", name="Ångra ändring framåt", exact=True)
        expect(undo).to_be_visible()
        p.reload()
        undo.click()
        dlg = p.get_by_role("dialog", name="Ångra i januari 2028")
        expect(dlg).to_contain_text("december 2028")
        expect(dlg).to_contain_text("8 400,00 kr → 8 000,00 kr")
        dlg.get_by_role("button", name="Ångra ändring", exact=True).click()
        expect(budget).to_have_value("8\u00a0000,00")
        self.assertEqual(next(i["budget"] for i in self.items((2028, 12)) if i["label"] == "Provhyra"), kr(8000))
        paid = p.get_by_role("checkbox", name="Betald: Provhyra", exact=True)
        paid.check()
        expect(p.get_by_role("button", name="Ångra senaste", exact=True)).to_be_visible()
        for option, button in [("Behåll budgetraderna", "Nollställ betalningar"),
                               ("Ta bort hela månadsbudgeten", "Ta bort månadsbudgeten")]:
            p.get_by_role("button", name="Månadsval", exact=True).click()
            p.get_by_role("button", name="Rensa månad", exact=True).click()
            clear = p.get_by_role("dialog", name="Rensa januari 2028")
            clear.get_by_label("Vad vill du göra?").select_option(label=option)
            clear.get_by_label("Bekräfta med lösenord").fill(PASSWORD)
            clear.get_by_role("button", name=button).click()
            restore = p.get_by_role("button", name="Ångra rensning", exact=True)
            expect(restore).to_be_visible()
            p.reload()
            restore.click()
            submit = dlg.get_by_role("button", name="Återställ månaden")
            expect(submit).to_be_disabled()
            if "Ta bort" in option:
                for width in (320, 390, 768, 1440):
                    p.set_viewport_size(dict(width=width, height=890))
                    for theme in ("light", "dark"):
                        p.emulate_media(color_scheme=theme)
                        self.assertTrue(dlg.locator(".d-body").evaluate("e=>e.scrollWidth<=e.clientWidth"))
                        shot(p, f"ångra-{width}-{theme}.png")
            dlg.get_by_label("Bekräfta med lösenord").fill(PASSWORD)
            submit.click()
            expect(dlg).to_have_count(0)
            expect(paid).to_be_checked()
            expect(p.get_by_role("button", name="Ångra kopiering")).to_be_visible()
        p.get_by_role("button", name="Ångra senaste", exact=True).click()
        dlg.get_by_role("button", name="Avbryt").click()
        expect(paid).to_be_checked()
        p.get_by_role("button", name="Ångra senaste", exact=True).click()
        dlg.get_by_role("button", name="Ångra ändring").click()
        expect(paid).not_to_be_checked()
        self.assertEqual(self.errors, [])

    def test_change_forward_and_clear_month(self):
        from tests.helpers import PASSWORD
        from tests.test_ui import shot
        self.existing_january()
        p = self.open_month(DEC)
        dialog = self.open_copy(p, "januari")
        dialog.get_by_label("Hela nästa år (2028)").check()
        dialog.get_by_role("button", name="Skapa 11 månader").click()
        self.assert_period(p, "Februari 2028", "2028", "Februari")
        p.get_by_role("button", name="Ändra Provhyra", exact=True).click()
        dlg = p.get_by_role("dialog", name="Provhyra")
        dlg.get_by_label("Budget", exact=True).fill("8200")
        choice = dlg.get_by_label("Ändra även kommande månader")
        expect(choice).not_to_be_checked()
        choice.check()
        dlg.get_by_role("button", name="Granska framåt").click()
        preview = p.get_by_role("dialog", name="Granska ändringen")
        expect(preview).to_contain_text("Mars 2028")
        expect(preview).not_to_contain_text("Januari 2028")

        def widths(el, name):
            for width in (320, 390, 768, 1440):
                p.set_viewport_size(dict(width=width, height=890))
                for theme in ("light", "dark"):
                    p.emulate_media(color_scheme=theme)
                    self.assertTrue(el.locator(".d-body").evaluate("e=>e.scrollWidth<=e.clientWidth"))
                    shot(p, f"{name}-{width}-{theme}.png")

        widths(preview, "framåt")
        preview.get_by_role("button", name="Spara framåt").click()
        expect(p.locator("dialog")).to_have_count(0)
        self.assertEqual(next(i["budget"] for i in self.items((2028, 12)) if i["label"] == "Provhyra"), kr(8200))
        self.assertEqual(next(i["budget"] for i in self.items(JAN) if i["label"] == "Provhyra"), kr(8700))
        budget = p.get_by_label("Budget Provhyra", exact=True)
        budget.fill("8300")
        budget.press("Enter")
        p.get_by_role("button", name="Ändra framåt…").click()
        expect(preview).to_contain_text("Mars 2028")
        preview.get_by_role("button", name="Spara framåt").click()
        expect(p.locator("dialog")).to_have_count(0)
        expect(budget).to_have_value("8\u00a0300,00")
        p.get_by_role("checkbox", name="Betald: Provhyra", exact=True).check()
        p.get_by_role("button", name="Månadsval", exact=True).click()
        p.get_by_role("button", name="Rensa månad", exact=True).click()
        clear = p.get_by_role("dialog", name="Rensa februari 2028")
        clear.get_by_label("Vad vill du göra?").select_option(label="Behåll budgetraderna")
        expect(clear.get_by_text("1 betalmarkering och")).to_be_visible()
        clear.get_by_label("Bekräfta med lösenord").fill(PASSWORD)
        clear.get_by_role("button", name="Nollställ betalningar").click()
        expect(clear).to_have_count(0)
        expect(budget).to_have_value("8\u00a0300,00")
        expect(p.get_by_role("checkbox", name="Betald: Provhyra", exact=True)).not_to_be_checked()
        p.get_by_role("button", name="Månadsval", exact=True).click()
        p.get_by_role("button", name="Rensa månad", exact=True).click()
        clear.get_by_label("Vad vill du göra?").select_option(label="Ta bort hela månadsbudgeten")
        remove = clear.get_by_role("button", name="Ta bort månadsbudgeten")
        expect(remove).to_be_disabled()
        expect(clear.get_by_text("inklusive inkomster")).to_be_visible()
        widths(clear, "rensa")
        clear.get_by_label("Bekräfta med lösenord").fill(PASSWORD)
        remove.click()
        expect(p.get_by_text("Ingen budget för februari 2028 ännu")).to_be_visible()
        self.assertEqual(next(i["budget"] for i in self.items((2028, 3)) if i["label"] == "Provhyra"), kr(8300))
        self.assertEqual(self.errors, [])

    def test_whole_next_year_and_undo(self):
        from tests.test_ui import shot
        self.existing_january()
        january = self.items(JAN)
        p = self.open_month(DEC)
        dialog = self.open_copy(p, "januari")
        check = dialog.get_by_label("Hela nästa år (2028)")
        check.check()
        submit = dialog.get_by_role("button", name="Skapa 11 månader")
        expect(submit).to_be_enabled()
        expect(dialog.locator(".year-existing")).to_contain_text("Januari")
        self.assertIsNone(calc.load_month(self.conn, 2028, 2)[0])
        dialog.locator(".year-choices summary").click()
        dialog.get_by_role("checkbox", name=re.compile("Provgym")).uncheck()
        expect(submit).to_be_enabled()
        dialog.locator(".year-choices summary").click()
        for width in (320, 390, 768, 1440):
            p.set_viewport_size(dict(width=width, height=890))
            for theme in ("light", "dark"):
                p.emulate_media(color_scheme=theme)
                self.assertTrue(dialog.locator(".d-body").evaluate("e=>e.scrollWidth<=e.clientWidth"))
                shot(p, f"kopiera-ar-{width}-{theme}.png")
        feb = dialog.locator(".year-copy details").first
        feb.locator("summary").click()
        expect(feb).to_contain_text("2028-02-28")
        expect(feb).not_to_contain_text("Provgym")
        submit.click()
        self.assert_period(p, "Februari 2028", "2028", "Februari")
        self.assertEqual(self.items(JAN), january)
        self.assertEqual(len(self.items((2028, 12))), 3)
        p.get_by_role("button", name="Ångra kopiering").click()
        dialog.get_by_label("Ångra årskopieringen").check()
        expect(dialog).to_contain_text("februari, mars")
        dialog.get_by_role("button", name="Ångra", exact=True).click()
        expect(p.get_by_text("Ingen budget för februari 2028 ännu")).to_be_visible()
        self.assertIsNone(calc.load_month(self.conn, 2028, 12)[0])
        self.assertEqual(self.items(JAN), january)
        self.assertEqual(self.errors, [])

    def test_existing_next_month_over_new_year(self):
        self.existing_january()
        # En senare månad får inte bli källa bara för att den finns.
        self.post("items", year=2028, month=5, kind="bill", label="Provpost maj", budget=kr(1))
        december, january = self.items(DEC), self.items(JAN)
        p = self.open_month(DEC)
        self.assert_period(p, "December 2027", "2027", "December")

        dialog = self.open_copy(p, "januari")
        expect(dialog).to_contain_text("December 2027 → Januari 2028")
        expect(dialog).to_contain_text("Januari 2028 finns redan. Bara det som saknas läggs till.")
        expect(dialog.get_by_label("Kopiera från")).to_have_value("2027-12")
        expect(dialog).to_contain_text("2 nya poster till januari 2028")
        lines = dialog.locator(".planline")
        expect(lines).to_have_count(2)
        expect(lines.filter(has_text="Provlön")).to_contain_text("30\u00a0000,00\u00a0kr")
        expect(lines.filter(has_text="Provgym")).to_contain_text("300,00\u00a0kr")
        expect(dialog).to_contain_text("Hoppas över för att behålla befintliga belopp: Provhyra, Provel")
        dialog.get_by_role("button", name="Avbryt").click()
        expect(dialog).to_have_count(0)
        self.assertEqual(self.items(JAN), january)

        dialog = self.open_copy(p, "januari")
        dialog.get_by_role("button", name="Komplettera", exact=True).click()
        expect(dialog).to_have_count(0)
        self.assert_period(p, "Januari 2028", "2028", "Januari")

        after = self.items(JAN)
        old = {i["id"]: i for i in january}
        self.assertEqual({i["id"]: i for i in after if i["id"] in old}, old)
        added = [i for i in after if i["id"] not in old]
        self.assertEqual(sorted((i["label"], i["budget"]) for i in added),
                         [("Provgym", kr(300)), ("Provlön", kr(30000))])
        for item in added:
            self.assertFalse(item["paid"], item["label"])
            self.assertIsNone(item["actual"], item["label"])
            self.assertEqual(item["due_date"], "2028-01-28")
        self.assertEqual(self.items(DEC), december)

        # Upprepad kopiering ger besked i stället för dubbletter.
        p.get_by_role("button", name="Föregående månad").click()
        self.assert_period(p, "December 2027", "2027", "December")
        dialog = self.open_copy(p, "januari")
        expect(dialog).to_contain_text("Inget att lägga till. Januari 2028 ändras inte.")
        expect(dialog.locator(".planline")).to_have_count(0)
        expect(dialog.get_by_role("button", name="Komplettera", exact=True)).to_be_disabled()
        self.assertEqual(self.items(JAN), after)
        self.assertEqual(self.errors, [])

    def test_missing_next_month_and_calendar(self):
        p = self.open_month(DEC)
        self.assert_period(p, "December 2027", "2027", "December")
        dialog = self.open_copy(p, "januari")
        expect(dialog).to_contain_text("December 2027 → Januari 2028")
        expect(dialog).not_to_contain_text("finns redan")
        expect(dialog).to_contain_text("4 nya poster till januari 2028")
        self.assertIsNone(calc.load_month(self.conn, *JAN)[0])
        dialog.get_by_role("button", name="Skapa månad").click()
        self.assert_period(p, "Januari 2028", "2028", "Januari")
        self.assertEqual([(i["paid"], i["actual"]) for i in self.items(JAN)], [(0, None)] * 4)
        # Årsväljaren behåller månaden och månadsknappen behåller året.
        p.get_by_label("Välj år", exact=True).select_option("2027")
        self.assert_period(p, "Januari 2027", "2027", "Januari")
        p.locator(".months").get_by_role("button", name="December").click()
        self.assert_period(p, "December 2027", "2027", "December")
        self.assertEqual(self.errors, [])

    def test_change_source_and_choose_posts_on_mobile(self):
        self.existing_january()
        january = self.items(JAN)
        for width in (320, 390):
            p = self.open_month(DEC, width)
            dialog = self.open_copy(p, "januari")
            dialog.get_by_label("Kopiera från").select_option("2027-11")
            expect(dialog).to_contain_text("November 2027 → Januari 2028")
            expect(dialog.locator(".planline").filter(has_text="Provlön")).to_contain_text("30\u00a0001,00\u00a0kr")
            dialog.get_by_label("Starta med").select_option("select")
            expect(dialog).to_contain_text("Välj minst en post att kopiera.")
            submit = dialog.get_by_role("button", name="Komplettera", exact=True)
            expect(submit).to_be_disabled()
            dialog.get_by_role("checkbox", name="Provgym").check()
            expect(dialog).to_contain_text("1 ny post till januari 2028")
            expect(submit).to_be_enabled()
            self.assertTrue(p.evaluate("""() => { const b=document.querySelector("dialog .d-body");
                return b.scrollWidth<=b.clientWidth && document.documentElement.scrollWidth<=innerWidth; }"""), width)
            dialog.get_by_role("button", name="Avbryt").click()
            self.assertEqual(self.items(JAN), january)
        self.assertEqual(self.errors, [])

    def test_existing_bank_can_be_chosen_after_archive(self):
        aid = self.conn.execute("INSERT INTO accounts(name,kind,opening,opening_year,opening_month) "
                                "VALUES('Ny bank','bank',10000,2027,1)").lastrowid
        self.post("items", year=2028, month=1, kind="net_salary", label="Prov", budget=kr(400), paid=True)
        self.assertEqual(self.c.req("DELETE", "/api/accounts/1?year=2028", {})[0], 200)
        p = self.open_month(DEC, width=390)
        p.locator("#month-state").wait_for()
        p.goto(f"{self.base}/#/konton/2028")
        choose = p.get_by_role("button", name="Använd som lönekonto")
        choose.click()
        with p.expect_response("**/payroll") as result:
            p.get_by_role("button", name="Välj lönekonto", exact=True).click()
        self.assertTrue(result.value.ok)
        choose.wait_for(state="detached")
        self.assertEqual(calc.account_ledger(self.conn, aid, (2027, 12))["actual_balance"], kr(100))
        self.assertEqual(calc.account_ledger(self.conn, aid, (2028, 1))["actual_balance"], kr(500))
        self.assertEqual(self.c.req("POST", f"/api/accounts/{aid}/payroll", {"year": 2028, "name": "Ny bank"})[0], 409)
        self.assertFalse(self.errors, self.errors)

    def test_partial_month_and_forecast_basis(self):
        self.post("items", year=2028, month=3, kind="bill", label="Extra avgift", budget=kr(99), recurring=False)
        p = self.open_month(DEC, width=390)
        p.locator("#month-state").wait_for()
        p.goto(f"{self.base}/#/ar/2028")
        rows = p.locator(".forecast tbody tr")
        self.assertIn("Delvis ifylld", rows.nth(2).inner_text())
        self.assertIn("Från december 2027", rows.nth(3).inner_text())
        self.assertIn("delvis ifylld", p.locator(".card").filter(has=p.locator(".forecast")).inner_text())
        self.assertFalse(self.errors, self.errors)
        self.assertFalse(self.items((2028, 4)))

    def test_old_undo_dialog_and_reopened_month(self):
        src = dict(year=2027, month=12, mode="full")
        def copy():
            preview = self.post("month/2028/1/preview", **src)
            return self.post("month/2028/1/apply", revision=preview["revision"], **src)
        copy()
        page = self.open_month(JAN, width=320)
        undo = page.get_by_role("button", name="Ångra kopiering", exact=True)
        undo.click()
        dialog = page.get_by_role("dialog", name="Ångra kopiering")
        expect(dialog).to_contain_text("Hela månaden tas bort")
        expect(dialog).to_contain_text("Provhyra")
        self.post("items", year=2027, month=12, kind="bill", label="Tillägg", budget=kr(70))
        current = copy()
        dialog.get_by_role("button", name="Ångra", exact=True).click()
        expect(dialog.get_by_role("alert")).to_contain_text("ändrats")
        self.assertEqual(len(self.items(JAN)), 5)
        dialog.get_by_role("button", name="Avbryt").click()
        done = self.post("month/2028/1/status", status="done", revision=current["status_revision"])
        page.reload()
        undo.click()
        expect(dialog).to_contain_text("Månaden är klar")
        expect(dialog.get_by_role("button", name="Ångra", exact=True)).to_have_count(0)
        self.post("month/2028/1/status", status="started", revision=done["status_revision"])
        page.reload()
        undo.click()
        expect(dialog).to_contain_text("Tillägg")
        expect(dialog).not_to_contain_text("Provhyra")
        dialog.get_by_role("button", name="Ångra", exact=True).click()
        expect(dialog).to_have_count(0)
        self.assertEqual(len(self.items(JAN)), 4)
        self.assertEqual([e for e in self.errors if "409" not in e], [])

    def test_target_changed_while_dialog_is_open(self):
        p = self.open_month(DEC)
        dialog = self.open_copy(p, "januari")
        expect(dialog).to_contain_text("4 nya poster till januari 2028")
        # Januari skapas i ett annat fönster efter förhandsvisningen.
        self.post("items", year=2028, month=1, kind="bill", label="Provhyra", budget=kr(9100))
        dialog.get_by_role("button", name="Skapa månad").click()
        expect(dialog).to_contain_text("Underlaget ändrades. Granska igen.")
        expect(dialog).to_contain_text("Januari 2028 finns redan.")
        expect(dialog).to_contain_text("3 nya poster till januari 2028")
        self.assertEqual([i["label"] for i in self.items(JAN)], ["Provhyra"])
        dialog.get_by_role("button", name="Komplettera", exact=True).click()
        self.assert_period(p, "Januari 2028", "2028", "Januari")
        rows = self.items(JAN)
        self.assertEqual(len(rows), 4)
        self.assertEqual([i["budget"] for i in rows if i["label"] == "Provhyra"], [kr(9100)])
        # Webbläsaren loggar det väntade 409-svaret. Inget annat fel får förekomma.
        self.assertEqual([e for e in self.errors if "409" not in e], [])


if __name__ == "__main__":
    unittest.main()
