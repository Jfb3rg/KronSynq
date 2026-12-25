"""Kalkyler, import och inställningar från 0.4.0-dev. Alla namn och belopp är påhittade."""
import os
import unittest

import openpyxl

from app import db, xlsx_import
from app.xlsx_util import save_with_cache
from tests import test_ui
from tests.helpers import PASSWORD, TempDataMixin, XLSX, kr

STOP = xlsx_import.STOP
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def fixture():
    with open(XLSX, "rb") as f:
        return f.read()


class ImportCount(TempDataMixin, unittest.TestCase):
    """Antalet i förhandsgranskningen ska vara det antal poster som sparas."""

    def preview(self, data, year=2025):
        return xlsx_import.analyze(data, year, None, "fiktiv.xlsx", self.conn)

    def commit(self, p, decisions=None, strategies=None):
        with db.tx(self.conn):
            return xlsx_import.commit(self.conn, p, decisions, strategies)[1]

    def planned(self, p, decisions=None):
        chosen = {**{f["id"]: f["default"] for f in p["flags"]}, **(decisions or {})}
        xlsx_import._attach_comparison(p, chosen)
        return {m["month"]: m["proposal"]["planned"] for m in p["months"]}

    def count(self):
        return self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]

    def month_book(self, extra=None):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "1"
        cells = {"B4": "Lön", "C4": 30000, "G2": "Hyra", "H2": 8000, "G3": "El", "H3": 500,
                 "B22": "Transport", "C22": 700, "B23": "Skattereserv", "C23": 500, **(extra or {})}
        for ref, value in cells.items():
            ws[ref] = value
        return save_with_cache(wb)

    def test_244_rows_and_two_allocations_per_month_give_268(self):
        p = self.preview(fixture())
        self.assertEqual((p["counts"]["items"], p["counts"]["allocations"], p["counts"]["expected"]), (244, 24, 268))
        self.assertEqual({x["allocations"] for x in self.planned(p).values()}, {2})
        before = list(self.conn.iterdump())
        self.planned(p)
        self.assertEqual(list(self.conn.iterdump()), before, "förhandsgranskningen får inte skriva")
        self.assertEqual(self.commit(p)["items"], 268)
        self.assertEqual(self.count(), 268)

    def test_every_choice_is_counted(self):
        p = self.preview(fixture())
        decisions = {}
        for f in p["flags"]:
            if f["type"] == "outside_sum":
                decisions[f["id"]] = "bill"
            elif f["type"] in ("empty_value", "review"):
                decisions[f["id"]] = "ignore"
        plan = self.planned(p, decisions)
        self.assertEqual(sum(x["outside"] for x in plan.values()), 2)
        self.assertEqual(sum(x["removed"] for x in plan.values()), 3)
        expected = sum(x["total"] for x in plan.values())
        self.assertEqual(expected, 268 + 2 - 3)
        self.assertEqual(self.commit(p, decisions)["items"], expected)

    def test_existing_months_are_skipped_by_default_and_replace_counts_all(self):
        self.commit(self.preview(fixture()))
        p = self.preview(fixture())
        self.assertEqual(p["counts"]["expected"], 0)
        plan = self.planned(p)
        decisions = {f["id"]: "accept" for f in p["flags"] if f["type"] == "replace_links"}
        summary = self.commit(p, decisions, {"1": "replace", "2": "merge"})
        self.assertEqual(summary["items"], plan[1]["total"] + plan[2]["merge"])
        self.assertEqual(plan[2]["merge"], 0)
        self.assertEqual(self.count(), 268)

    def test_merge_counts_new_and_chosen_rows(self):
        self.commit(self.preview(self.month_book()))
        p = self.preview(self.month_book({"G2": "Ny avgift", "H2": 900, "G4": "Bredband", "H4": 300}))
        conflict = "merge_conflict:1:H2"
        plan = self.planned(p)[1]
        self.assertEqual((plan["merge"], plan["open_merge"], plan["open"]), (1, [conflict], []))
        with self.assertRaises(xlsx_import.ImportFailure):
            self.commit(p, None, {"1": "merge"})
        for answer, expected in (("skip", 1), ("add", 2)):
            with self.subTest(answer=answer):
                plan = self.planned(p, {conflict: answer})[1]
                self.assertEqual((plan["merge"], plan["open_merge"]), (expected, []))
        self.assertEqual(self.commit(p, {conflict: "add"}, {"1": "merge"})["items"], 2)

    def test_blank_month_is_filled_and_counted(self):
        db.get_or_create_month(self.conn, 2025, 1)
        p = self.preview(self.month_book())
        self.assertEqual(p["existing_months"], [{"month": 1, "items": 0, "blank": True}])
        self.assertEqual(p["counts"]["expected"], 5)
        self.assertEqual(self.commit(p, None, {"1": "skip"})["items"], 5)

    def test_month_with_only_income_setting_is_protected(self):
        mid = db.get_or_create_month(self.conn, 2025, 1)[0]
        self.conn.execute("UPDATE months SET gross=? WHERE id=?", (kr(40000), mid))
        p = self.preview(self.month_book())
        self.assertFalse(p["existing_months"][0]["blank"])
        self.assertEqual(p["counts"]["expected"], 0)
        self.assertEqual(self.commit(p, None, {"1": "skip"})["items"], 0)

    def test_open_questions_match_what_stops_the_import(self):
        p = self.preview(self.month_book({"N2": "Banklån", "O2": 1000, "N3": "Banklån", "O3": 500}))
        plan = self.planned(p)[1]
        asked = [f["id"] for f in p["flags"] if f["type"] == "loan_link"]
        self.assertEqual(sorted(plan["open"]), sorted(asked))
        self.assertEqual(len(asked), 2)
        with self.assertRaises(xlsx_import.ImportFailure):
            self.commit(p)
        answers = {fid: "none" for fid in asked}
        self.assertEqual(self.planned(p, answers)[1]["open"], [])
        self.assertEqual(self.commit(p, answers)["items"], 5)

    def test_empty_sheet_counts_only_when_chosen(self):
        wb = openpyxl.Workbook()
        wb.active.title = "1"
        wb.active["G2"] = "Hyra"
        p = self.preview(save_with_cache(wb))
        self.assertEqual((p["counts"]["items"], p["counts"]["expected"]), (0, 0))
        choice = {"empty_month:1:A1": "import"}
        plan = self.planned(p, choice)[1]
        self.assertEqual(self.commit(p, choice)["items"], plan["total"])
        self.assertEqual(plan["total"], 1)


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class Browser(unittest.TestCase):
    def setUp(self):
        self.ui = test_ui.UiTest()
        self.ui.setUp()
        self.addCleanup(self.ui.tearDown)
        self.p = self.ui.page(390, 844)
        self.p.set_default_timeout(6000)
        self.p.goto(self.ui.base + "/")
        self.p.get_by_label("Användarnamn").fill("testare")
        self.p.get_by_label("Lösenord (minst 10 tecken)").fill(PASSWORD)
        self.p.get_by_label("Upprepa lösenord").fill(PASSWORD)
        self.p.get_by_role("button", name="Skapa konto och logga in").click()
        self.p.wait_for_selector("text=Ingen budget för")

    def tearDown(self):
        self.assertEqual(self.ui.errors, [])

    def go(self, path):
        self.p.goto(self.ui.base + "/#/" + path)

    def button(self, name, **kw):
        return self.p.get_by_role("button", name=name, exact=True, **kw)

    def fits(self):
        self.assertTrue(self.p.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def setting(self, key):
        return self.ui.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()[0]

    def choose_file(self, data=None, year="2025"):
        p = self.p
        p.get_by_label("Välj Excel-fil").set_input_files(
            {"name": "prov.xlsx", "mimeType": MIME, "buffer": data or fixture()})
        p.get_by_label("År för månadsbladen 1–12").fill(year)
        self.button("Förhandsgranska").click()
        p.wait_for_selector("#imp-compare table")

    def test_calc_rows_have_names_and_fit_on_mobile(self):
        p = self.p
        self.go("kalkyler")
        p.get_by_label("Kalkyltyp").select_option("fordon")
        self.button("+ Ny kalkyl").click()
        dlg = p.locator("dialog")
        body = dlg.locator(".d-body")
        for width in (320, 390, 768, 1440):
            p.set_viewport_size({"width": width, "height": 844})
            for theme in ("light", "dark"):
                p.emulate_media(color_scheme=theme)
                self.assertTrue(body.evaluate("e => e.scrollWidth <= e.clientWidth"), width)
                test_ui.shot(p, f"kalkyl-{width}-{theme}.png")
        names = dlg.locator("tbody input").evaluate_all("els => els.map(e => e.getAttribute('aria-label'))")
        self.assertEqual(len(names), 20)
        self.assertEqual(len(set(names)), 20, names)
        for text in ("Belopp (kr)", "Antal", "Period (månader)", "Andel (%)"):
            test_ui.expect(dlg.get_by_text(text, exact=True).first).to_be_visible()
        # Namnet på fälten följer benämningen.
        dlg.get_by_label("Benämning, rad 2").fill("Bilförsäkring")
        amount = dlg.get_by_label("Belopp (kr), Bilförsäkring", exact=True)
        amount.fill("12x")
        test_ui.expect(amount).to_have_attribute("aria-invalid", "true")
        test_ui.expect(dlg.get_by_text("Skriv ett belopp, till exempel 1 234,50.")).to_be_visible()
        self.button("Spara").click()
        test_ui.expect(dlg.get_by_role("alert")).to_contain_text("Kalkylen är inte sparad")
        test_ui.expect(amount).to_be_focused()
        amount.fill("1 200,50")
        period = dlg.get_by_label("Period (månader), Bilförsäkring", exact=True)
        period.fill("0")
        test_ui.expect(dlg.locator(".calc-result")).to_contain_text("Rätta först: Period (månader), Bilförsäkring")
        period.fill("12")
        test_ui.expect(dlg.locator(".calc-result")).to_contain_text("Per månad = 100,04\u00a0kr")
        self.button("+ Rad").click()
        test_ui.expect(dlg.get_by_label("Benämning, rad 5")).to_be_focused()
        self.button("Ta bort Ny rad").click()
        test_ui.expect(dlg.locator("tbody tr")).to_have_count(4)
        self.button("Spara").click()
        test_ui.expect(dlg).to_have_count(0)
        test_ui.expect(p.locator(".cards2 .card")).to_have_count(1)

    def test_calc_with_people(self):
        p = self.p
        self.go("kalkyler")
        self.button("+ Ny kalkyl").click()
        dlg = p.locator("dialog")
        dlg.get_by_label("Belopp per månad (kr), Person 1").fill("1000")
        dlg.get_by_label("Dagar, Person 1").fill("4")
        dlg.get_by_label("Avdrag per dag (kr), Person 1").fill("50")
        test_ui.expect(dlg.locator(".calc-result")).to_contain_text("Underhåll totalt = 800,00\u00a0kr")
        dlg.get_by_label("Dagar, Person 1").fill("-1")
        test_ui.expect(dlg.get_by_text("Antal dagar kan inte vara negativt.")).to_be_visible()
        self.button("Avbryt").click()

    def test_delete_calc_needs_confirmation(self):
        p = self.p
        p.evaluate("""() => api("POST","/api/calcs",{type:"fri",name:"Provkalkyl",
            params:{rows:[{label:"A",amount:"100",qty:1,per_months:1,share_pct:100}]}})""")
        self.go("kalkyler")
        self.button("Öppna").click()
        self.button("Ta bort").click()
        ask = p.get_by_role("dialog", name="Ta bort kalkylen?")
        test_ui.expect(ask).to_contain_text("Provkalkyl")
        ask.get_by_role("button", name="Avbryt").click()
        test_ui.expect(ask).to_have_count(0)
        test_ui.expect(p.get_by_role("dialog", name="Provkalkyl")).to_be_visible()
        sql = "SELECT COUNT(*) FROM calcs"
        self.assertEqual(self.ui.conn.execute(sql).fetchone()[0], 1)
        self.button("Ta bort").click()
        ask.get_by_role("button", name="Ta bort kalkylen", exact=True).click()
        test_ui.expect(p.get_by_text("Inga kalkyler ännu.")).to_be_visible()
        self.assertEqual(self.ui.conn.execute(sql).fetchone()[0], 0)

    def test_import_overview_matches_saved_rows(self):
        p = self.p
        self.go("import")
        test_ui.expect(p.locator("#export-card")).to_contain_text("kan därför inte återställa")
        test_ui.expect(p.locator("#backup-card")).to_contain_text("Hela databasen")
        self.choose_file()
        expected = p.locator("#imp-expected")
        test_ui.expect(expected).to_have_text("268 poster läggs till")
        test_ui.expect(p.locator("#imp-left")).to_contain_text("Inga beslut återstår")
        p.get_by_text("Så räknas antalet").click()
        count = p.locator(".imp-count")
        for text in ("Rader på månadsbladen244", "Avsättningar till Transport och Fordonsskatt & linser+24", "Läggs till268"):
            test_ui.expect(count).to_contain_text(text)
        test_ui.expect(p.locator("[data-type=autogiro_savings]")).not_to_have_attribute("open", "")
        p.locator("[data-decision=autogiro_savings] button").click()
        test_ui.expect(p.locator("[data-type=autogiro_savings] select[data-flag]").first).to_be_focused()
        p.locator("[data-type=outside_sum] select[data-flag]").first.select_option("bill")
        test_ui.expect(expected).to_have_text("269 poster läggs till")
        test_ui.expect(count).to_have_attribute("open", "")
        for width in (320, 390, 768, 1440):
            p.set_viewport_size({"width": width, "height": 844})
            for theme in ("light", "dark"):
                p.emulate_media(color_scheme=theme)
                self.fits()
                test_ui.shot(p, f"import-{width}-{theme}.png")
        with p.expect_response("**/api/import/commit") as got:
            self.button("Importera").click()
        self.assertEqual(got.value.json()["summary"]["items"], 269)
        self.assertEqual(self.ui.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], 269)
        test_ui.expect(p.get_by_text("Import klar med 269 poster")).to_be_visible()
        # Samma fil igen: allt hoppas över tills ett annat val görs.
        self.choose_file()
        test_ui.expect(expected).to_have_text("0 poster läggs till")
        test_ui.expect(self.button("Importera ändå (dubblett)")).to_be_visible()
        january = p.get_by_label("Januari (", exact=False)
        january.focus()
        january.select_option("replace")
        test_ui.expect(january).to_be_focused()
        test_ui.expect(expected).not_to_have_text("0 poster läggs till")
        p.get_by_label("Samma val för alla befintliga månader").select_option("skip")
        test_ui.expect(january).to_have_value("skip")
        test_ui.expect(expected).to_have_text("0 poster läggs till")

    def test_open_decision_is_listed_first_and_focused_after_stop(self):
        p = self.p
        wb = openpyxl.Workbook()
        wb.active.title = "1"
        for row, balance in ((2, 1000), (3, 500)):
            wb.active[f"N{row}"], wb.active[f"O{row}"] = "Banklån", balance
        self.go("import")
        self.choose_file(save_with_cache(wb))
        left = p.locator("#imp-left")
        test_ui.expect(left).to_contain_text("2 beslut återstår")
        test_ui.expect(p.locator(".imp-decisions li").first).to_contain_text("2 att välja")
        with p.expect_response("**/api/import/commit") as got:
            self.button("Importera").click()
        self.assertEqual(got.value.status, 400)
        choices = p.locator("[data-type=loan_link] select")
        test_ui.expect(choices.first).to_be_focused()
        self.ui.errors.clear()  # webbläsaren loggar det väntade 400-svaret
        choices.nth(0).select_option("none")
        test_ui.expect(left).to_contain_text("1 beslut återstår")
        choices.nth(1).select_option("none")
        test_ui.expect(left).to_contain_text("Inga beslut återstår")

    def test_moved_file_gives_a_message(self):
        path = os.path.join(self.ui.tmp, "prov.xlsx")
        with open(path, "wb") as f:
            f.write(fixture())
        p = self.p
        self.go("import")
        p.get_by_label("Välj Excel-fil").set_input_files(path)
        # Flytta den valda testfilen så att läsningen misslyckas oavsett tidsupplösning.
        os.rename(path, path + ".flyttad")
        self.button("Förhandsgranska").click()
        test_ui.expect(p.get_by_text("Välj filen igen.")).to_be_visible()
        test_ui.expect(p.locator("#imp-result")).to_be_empty()

    def test_settings_save_directly_and_follow_header_button(self):
        p = self.p
        self.go("installningar")
        status = p.locator("#set-status")
        theme = p.get_by_role("combobox", name="Tema", exact=True)
        theme.select_option("light")
        test_ui.expect(status).to_have_text("Tema: sparat.")
        p.get_by_role("button", name="Byt tema").click()
        test_ui.expect(theme).to_have_value("dark")
        test_ui.expect(p.locator("html")).to_have_attribute("data-theme", "dark")
        p.get_by_label("Månadsvy").select_option("detail")
        test_ui.expect(status).to_have_text("Månadsvy: sparat.")
        weeks = p.get_by_label("Veckor per månad", exact=False)
        weeks.fill("5")
        weeks.press("Tab")
        test_ui.expect(status).to_have_text("Veckor per månad: sparat.")
        self.assertEqual(self.setting("weeks_per_month"), "5")
        weeks.fill("9")
        weeks.press("Tab")
        test_ui.expect(status).to_contain_text("sparades inte. Ange 1–6 veckor.")
        test_ui.expect(weeks).to_have_value("5")
        self.assertEqual(self.setting("weeks_per_month"), "5")
        fx = p.get_by_role("checkbox", name="Hämta valutakurs", exact=False)
        before = fx.is_checked()
        fx.click()
        test_ui.expect(status).to_have_text("Valutakurs: sparat.")
        self.assertEqual(self.setting("fx_input_enabled"), "0" if before else "1")
        p.reload()
        test_ui.expect(theme).to_have_value("dark")
        test_ui.expect(weeks).to_have_value("5")
        test_ui.expect(p.get_by_label("Månadsvy")).to_have_value("detail")

    def test_failed_direct_save_restores_the_choice(self):
        p = self.p
        self.go("installningar")
        weeks = p.get_by_label("Veckor per månad", exact=False)
        before = weeks.input_value()
        p.route("**/api/settings", lambda r: r.fulfill(status=500, json={"error": "Provfel"})
                if r.request.method == "PATCH" else r.continue_())
        weeks.fill("6")
        weeks.press("Tab")
        test_ui.expect(p.locator("#set-status")).to_have_text("Veckor per månad sparades inte. Provfel")
        test_ui.expect(weeks).to_have_value(before)
        self.ui.errors.clear()  # webbläsaren loggar det simulerade 500-svaret

    def test_advanced_settings_are_separate_and_use_one_save(self):
        p = self.p
        self.go("installningar")
        test_ui.expect(p.get_by_label("Chat-id")).to_be_hidden()
        test_ui.expect(self.button("Spara")).to_have_count(0)
        p.locator("#set-advanced > summary").click()
        status = p.locator("#adv-status")
        p.get_by_label("Chat-id").fill("prov-1")
        p.get_by_label("Adress till kurstjänsten (https)").fill("https://kurs.example")
        test_ui.expect(status).to_have_text("Osparade ändringar.")
        p.get_by_label("Dagar före förfallodag").fill("99")
        self.button("Spara").click()
        test_ui.expect(status).to_contain_text("Inte sparat.")
        p.get_by_label("Dagar före förfallodag").fill("7")
        self.button("Spara").click()
        test_ui.expect(status).to_have_text("Sparat.")
        self.assertEqual([self.setting(k) for k in ("notify_tg_chat", "fx_auto_url", "notify_days_before")],
                         ["prov-1", "https://kurs.example", "7"])
        for width in (320, 390, 768, 1440):
            p.set_viewport_size({"width": width, "height": 844})
            for theme in ("light", "dark"):
                p.emulate_media(color_scheme=theme)
                self.fits()
                test_ui.shot(p, f"installningar-{width}-{theme}.png")


if __name__ == "__main__":
    unittest.main()
