"""Webbläsarprov (Playwright, headless Chromium) i mobilbredd 390 och datorbredd 1440.

Hoppas över om Playwright saknas. Skärmdumpar sparas i SCREENSHOT_DIR om variabeln är satt.
"""
import os
import unittest

from tests.helpers import PASSWORD, ServerMixin, XLSX

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

SHOTS = os.environ.get("SCREENSHOT_DIR")


def shot(page, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, name), full_page=True)


@unittest.skipIf(sync_playwright is None, "Playwright saknas")
class UiTest(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch()
        self.errors = []

    def tearDown(self):
        self.browser.close()
        self.pw.stop()
        super().tearDown()

    def page(self, width, height, **kw):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, locale="sv-SE", **kw)
        p = ctx.new_page()
        p.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        return p

    def setup_and_import(self, p):
        p.goto(self.base + "/")
        p.get_by_label("Användarnamn").fill("testare")
        p.get_by_label("Lösenord (minst 10 tecken)").fill(PASSWORD)
        p.get_by_label("Upprepa lösenord").fill(PASSWORD)
        p.get_by_role("button", name="Skapa konto och logga in").click()
        p.wait_for_selector("text=Ingen budget för")
        p.goto(self.base + "/#/import")
        p.get_by_label("Välj Excel-fil").set_input_files(XLSX)
        p.get_by_label("År för månadsbladen 1–12").fill("2025")
        p.get_by_role("button", name="Förhandsgranska").click()
        p.wait_for_selector("text=Äldre kalkyl och förslag sida vid sida")
        p.wait_for_selector("#imp-compare table")
        shot(p, f"import-forhandsgranskning-{p.viewport_size['width']}.png")
        ov = p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(ov, 0, "import")
        with p.expect_response("**/api/import/commit") as response:
            p.get_by_role("button", name="Importera", exact=True).click()
        self.assertTrue(response.value.ok)
        # Rubriken finns redan före importen. Knappen visas först med den nya historikraden.
        expect(p.get_by_role("button", name="Ångra", exact=True)).to_be_visible()

    def test_desktop_1440(self):
        p = self.page(1440, 900)
        self.setup_and_import(p)
        p.goto(self.base + "/#/manad/2025/1")
        expect(p.locator("h1.label")).to_have_text("Januari 2025")
        expect(p.locator(".hero .t-value")).to_have_count(3)
        hero = p.locator(".hero .t-value").all_inner_texts()
        self.assertEqual(hero[1].replace(" ", " "), "14 500,00 kr")
        self.assertEqual(hero[2].replace(" ", " "), "4 500,00 kr")
        shot(p, "manad-1440.png")
        # tangentbordsredigering: ändra hyra (första fasta räkningen) och tryck Enter
        inp = p.get_by_label("Budget Hyra")
        inp.click()
        inp.fill("8 700")
        inp.press("Enter")
        expect(p.locator(".hero .t-value").nth(1)).to_have_text("14\u00a0000,00\u00a0kr")
        focused = p.evaluate("document.activeElement.getAttribute('aria-label')")
        self.assertEqual(focused, "Budget El")   # Enter flyttar ned i samma kolumn
        # formel bakom summa
        p.locator(".hero .tile").nth(1).get_by_role("button").click()
        p.wait_for_selector("dialog >> text=Disponibelt efter reserver =")
        p.keyboard.press("Escape")
        # månad 3: skattebetalning ur reserv ger samma disponibelt
        p.goto(self.base + "/#/manad/2025/3")
        expect(p.locator("h1.label")).to_have_text("Mars 2025")
        self.assertEqual(p.locator(".hero .t-value").nth(1).inner_text().replace(" ", " "), "14 500,00 kr")
        p.get_by_role("button", name="Kassaflöde").click()
        p.wait_for_selector("text=Kassaflöde lönekonto")
        shot(p, "kassaflode-1440.png")
        for view, text in (("ar/2025", "Alla tolv månader"), ("konton", "Konton, reserver och sparmål"), ("abonnemang", "Valutakurser"),
                           ("kalkyler", "Kalkyler"), ("installningar", "Säkerhetskopior")):
            p.goto(f"{self.base}/#/{view}")
            p.wait_for_selector(f"text={text}")
            shot(p, f"{view.replace('/', '-')}-1440.png")
        # nytt årsabonnemang via dialog: 1 200 kr/år ger 100 kr/mån jämförbart
        p.goto(self.base + "/#/abonnemang")
        p.get_by_role("button", name="+ Nytt abonnemang").click()
        dlg = p.locator("dialog")
        dlg.get_by_label("Namn").fill("Årsavgift förening")
        dlg.get_by_label("Period").select_option("year")
        dlg.get_by_label("Start / första debitering").fill("2025-03-01")
        dlg.get_by_label("Pris").fill("1 200")
        dlg.get_by_role("button", name="Spara").click()
        row = p.locator("tr", has_text="Årsavgift förening").first
        expect(row).to_contain_text("100,00\u00a0kr")
        expect(row).to_contain_text("1\u00a0200,00\u00a0kr")
        # kalkyl: förhandsgranskning före bokföring
        p.goto(self.base + "/#/kalkyler")
        p.get_by_label("Kalkyltyp").select_option("fordon")
        p.get_by_role("button", name="+ Ny kalkyl").click()
        p.locator("dialog tbody tr").first.locator("input").nth(1).fill("1800")
        expect(p.locator("dialog")).to_contain_text("Per månad = 150,00\u00a0kr")
        p.locator("dialog").get_by_role("button", name="Spara").click()
        expect(p.locator(".cards2 .card")).to_have_count(1)
        # drill-down i årsvyn
        p.goto(self.base + "/#/ar/2025")
        p.locator(".year-table tbody tr").first.locator("td.cell").first.click()
        p.wait_for_selector("dialog >> text=Lön (netto)")
        p.keyboard.press("Escape")
        self.assertEqual(self.errors, [])

    def test_mobile_390(self):
        p = self.page(390, 844, is_mobile=True, has_touch=True, device_scale_factor=2)
        self.setup_and_import(p)
        p.goto(self.base + "/#/manad/2025/2")
        expect(p.locator("h1.label")).to_have_text("Februari 2025")
        overflow = p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(overflow, 0)
        fs = p.evaluate("getComputedStyle(document.querySelector('.sumgrid input')).fontSize")
        self.assertEqual(fs, "16px")  # ingen autozoom på iOS
        before = p.locator(".hero .t-value").first.inner_text()
        box = p.locator(".mlist li").filter(has_text="Hyra").locator("input[type=checkbox]")
        bb = box.bounding_box()
        self.assertGreaterEqual(bb["width"], 24)
        box.tap()
        expect(p.locator(".hero .t-value").first).not_to_have_text(before)
        self.assertIn("paid", p.locator(".mlist li").filter(has_text="Hyra").first.get_attribute("class"))
        # ändra en rad via redigeringsark
        p.locator(".mlist li").filter(has_text="El").first.locator(".amtcol").tap()
        p.wait_for_selector("dialog[open]")
        p.locator("dialog").get_by_label("Utfall").fill("812,40")
        p.locator("dialog").get_by_role("button", name="Spara").tap()
        p.wait_for_selector("dialog", state="detached")
        self.assertIn("812,40", p.locator(".mlist li").filter(has_text="El").first.inner_text())
        shot(p, "manad-390.png")
        p.emulate_media(color_scheme="dark")
        shot(p, "manad-390-mork.png")
        bg = p.evaluate("getComputedStyle(document.body).backgroundColor")
        self.assertEqual(bg, "rgb(17, 19, 21)")
        for view in ("ar/2025", "abonnemang", "installningar", "konton", "kalkyler", "import"):
            p.goto(f"{self.base}/#/{view}")
            p.wait_for_timeout(400)
            ov = p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            self.assertLessEqual(ov, 0, view)
            shot(p, f"{view.replace('/', '-')}-390.png")
        self.assertEqual(self.errors, [])



    def test_widths_and_copy(self):
        p = self.page(390, 844)
        p.set_default_timeout(5000)
        self.setup_and_import(p)
        for width in (320,390,768,1440):
            p.set_viewport_size({"width":width,"height":800})
            for theme in ("light","dark"):
                p.emulate_media(color_scheme=theme)
                p.goto(self.base + "/#/manad/2025/12")
                p.reload()
                expect(p.locator("h1.label")).to_have_text("December 2025")
                expect(p.locator(".months button")).to_have_count(12)
                self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                self.assertTrue(p.evaluate("""[...document.querySelectorAll('.months button,.tabs a')].every(e=>{
                    let r=e.getBoundingClientRect();return r.left>=0 && r.right<=innerWidth && r.height>=36})"""))
                shot(p,f"december-{width}-{theme}.png")
                p.get_by_role("button",name="+ Ny post").click()
                expect(p.locator("dialog").get_by_label("Benämning")).to_be_focused()
                el=p.locator("dialog").get_by_label("Utfall")
                if width == 390:
                    p.set_viewport_size({"width":width,"height":360})
                el.scroll_into_view_if_needed()
                self.assertTrue(el.evaluate("""e=>{let r=e.getBoundingClientRect();
                  return document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===e}"""),(width,theme))
                el.click()
                expect(el).to_be_focused()
                p.set_viewport_size({"width":width,"height":800})
                p.keyboard.press("Escape")
                if width==1440:
                    fields=p.locator('table.items input[aria-label^="Utfall "]')
                    for n in (0,fields.count()//2,fields.count()-1):
                        fields.nth(n).click()
                        expect(fields.nth(n)).to_be_focused()
        p.get_by_role("button",name="Kopiera till januari").click()
        expect(p.locator(".planline").first).to_be_visible()
        p.get_by_role("button",name="Avbryt").click()
        p.get_by_role("button",name="Kopiera till januari").click()
        p.get_by_role("button",name="Skapa månad").click()
        expect(p.locator("h1.label")).to_have_text("Januari 2026")
        p.get_by_role("button",name="Obetalda",exact=True).click()
        expect(p.locator("table.items").first).to_be_visible()
        p.get_by_role("button",name="Ångra kopiering").click()
        p.get_by_role("button",name="Ångra",exact=True).click()
        expect(p.get_by_text("Ingen budget för januari 2026 ännu")).to_be_visible()
        self.assertEqual(self.errors,[])

    def test_edit_reserves_and_currency(self):
        import datetime
        from unittest.mock import patch
        from app import server, fx_quote
        p=self.page(1440,900)
        p.set_default_timeout(6000)
        self.setup_and_import(p)
        p.goto(self.base+"/#/manad/2025/1")
        expect(p.locator("h1.label")).to_have_text("Januari 2025")
        for field,value in [("Transport","2100"),("Skattereserv","700")]:
            box=p.get_by_role("textbox",name=field,exact=True)
            with p.expect_response("**/allocation"):
                box.fill(value)
                box.press("Enter")
            expect(box).to_have_value("2\u00a0100,00" if field=="Transport" else "700,00")
        expect(p.locator(".hero .t-value").nth(1)).to_have_text("14\u00a0200,00\u00a0kr")
        fx_quote.clear_cache()
        with patch.object(server,"AUTO_FX_FETCHER",return_value={
                "date":datetime.date.today().isoformat(),"rates":{"EUR":11.25,"USD":10.25}}) as fetch:
            cell=p.get_by_label("Budget Hyra",exact=True)
            cell.fill("15eur")
            cell.press("Enter")
            expect(cell).to_have_value("168,75")
            p.reload()
            expect(p.get_by_text("15,00 EUR =",exact=False).first).to_be_visible()
            p.set_viewport_size({"width":390,"height":780})
            p.reload()
            p.get_by_role("button",name="+ Ny post").click()
            dialog=p.locator("dialog")
            dialog.get_by_label("Benämning").fill("Provköp")
            dialog.get_by_label("Budget",exact=True).fill("12,50 USD")
            expect(dialog.locator(".currency-note").first).to_contain_text("128,13")
            shot(p,"valuta-390.png")
            dialog.get_by_role("button",name="Lägg till").click()
            expect(p.locator(".mlist li").filter(has_text="Provköp")).to_contain_text("128,13")
            self.assertEqual(fetch.call_count,1)
        fx_quote.clear_cache()
        for width in (320,390,768,1440):
            p.set_viewport_size({"width":width,"height":800})
            p.reload()
            card=p.locator(".reserve-card").filter(has_text="Fordonsskatt & linser").first
            if not card.evaluate("e=>e.open"): card.locator("summary").click()
            expect(card.get_by_text("Kommande tolv månader",exact=True)).to_be_visible()
            for theme in ("light","dark"):
                p.emulate_media(color_scheme=theme)
                self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"),(width,theme))
                shot(p,f"reserv-{width}-{theme}.png")
        card.get_by_role("button",name="Ny betalning").click()
        dialog=p.locator("dialog")
        dialog.get_by_label("Betalningen gäller").select_option("lenses")
        dialog.get_by_label("Benämning").fill("Provlinser")
        dialog.get_by_label("Budget",exact=True).fill("250")
        dialog.get_by_label("Betald",exact=True).check()
        dialog.get_by_role("button",name="Lägg till").click()
        expect(p.get_by_role("button",name="Följ endast budgeten")).to_be_visible()
        p.get_by_role("button",name="Följ endast budgeten").click()
        expect(p.get_by_role("button",name="Följ endast budgeten")).to_have_count(0)
        if not card.evaluate("e=>e.open"): card.locator("summary").click()
        card.get_by_role("button",name="Stäm av saldo").click()
        dialog.get_by_label("Avstämt slutsaldo").fill("1250")
        dialog.get_by_role("button",name="Spara").click()
        expect(dialog).to_have_count(0)
        self.assertEqual(self.errors,[])

    def test_transport_and_payment_filter(self):
        p = self.page(1440, 900)
        p.set_default_timeout(6500)
        self.setup_and_import(p)
        p.goto(self.base + "/#/manad/2025/1")
        expect(p.locator("h1.label")).to_have_text("Januari 2025")
        expect(p.locator(".reserve-card")).to_have_count(1)
        expect(p.locator(".reserve-card summary")).to_contain_text("Fordonsskatt & linser")
        expect(p.locator("#m-body").get_by_label("Budget Transport", exact=True)).to_have_count(0)
        with p.expect_response("**/allocation"):
            box = p.get_by_role("textbox", name="Transport", exact=True)
            box.fill("0")
            box.press("Enter")
        expect(p.locator(".hero .t-value").nth(1)).to_have_text("16 500,00 kr")
        p.reload()
        expect(box).to_have_value("0,00")
        with p.expect_response("**/api/items/*"):
            p.get_by_role("checkbox", name="Betald: Hyra", exact=True).check()
        p.get_by_role("button", name="Obetalda", exact=True).click()
        expect(p.locator("#tot-fixed")).to_have_text("2 800,00 kr")
        expect(p.locator("#tot-loans")).to_have_text("1 000,00 kr")
        p.get_by_role("button", name="Betalda", exact=True).click()
        expect(p.locator("#tot-fixed")).to_have_text("8 200,00 kr")
        p.get_by_role("button", name="Alla", exact=True).click()
        expect(p.locator("#tot-fixed")).to_have_text("11 000,00 kr")
        expect(p.locator("#tot-loans")).to_have_text("1 000,00 kr")
        self.assertEqual(self.errors, [])

    def test_confirm_duplicate_calculation(self):
        p = self.page(390, 844)
        p.set_default_timeout(6000)
        self.setup_and_import(p)
        p.goto(self.base + "/#/manad/2025/1")
        expect(p.locator("h1.label")).to_have_text("Januari 2025")
        p.evaluate("""async () => {
          const d = await api("POST","/api/calcs",{type:"underhall",name:"Exempel",
            params:{persons:[{monthly:210}]}});
          await api("POST","/api/calcs/"+d.calcs[0].id+"/book",{year:2025,month:1});
        }""")
        p.goto(self.base + "/#/kalkyler")
        p.get_by_role("button", name="Bokför…").click()
        book = p.get_by_role("button", name="Bokför", exact=True)
        book.click()
        confirm = p.get_by_role("dialog", name="Kalkylen finns redan")
        expect(confirm).to_contain_text("210,00 kr")
        confirm.get_by_role("button", name="Avbryt").click()
        expect(confirm).to_have_count(0)
        sql = "SELECT COUNT(*) FROM items WHERE series_key='calc-1'"
        self.assertEqual(self.conn.execute(sql).fetchone()[0], 1)
        book.click()
        confirm.get_by_role("button", name="Lägg till en gång till").click()
        expect(p.locator("h1.label")).to_have_text("Januari 2025")
        self.assertEqual(self.conn.execute(sql).fetchone()[0], 2)
        self.assertEqual(self.errors, [])

    def test_fill_empty_and_keep_explicit_zero(self):
        p = self.page(390, 844)
        p.set_default_timeout(6000)
        self.setup_and_import(p)
        p.goto(self.base + "/#/manad/2025/12")
        expect(p.locator("h1.label")).to_have_text("December 2025")
        p.evaluate('() => api("POST","/api/month/2026/1",{})')
        p.goto(self.base + "/#/manad/2026/1")
        expect(p.locator("h1.label")).to_have_text("Januari 2026")
        p.get_by_role("button", name="Komplettera").click()
        dialog = p.locator("dialog")
        fill = dialog.get_by_role("checkbox", name="Hämta även bruttolön", exact=False)
        expect(fill).not_to_be_checked()
        fill.check()
        expect(dialog).to_contain_text("Levnadsbudget 10 000,00 kr")
        dialog.get_by_role("button", name="Komplettera", exact=True).click()
        expect(dialog).to_have_count(0)
        p.locator(".overview-grid summary").click()
        expect(p.get_by_label("Levnadsbudget", exact=True)).to_have_value("10\u00a0000,00")
        box = p.get_by_role("textbox", name="Transport", exact=True)
        with p.expect_response("**/allocation"):
            box.fill("0")
            box.press("Enter")
        expect(box).to_have_value("0,00")
        p.get_by_role("button", name="Komplettera").click()
        expect(dialog).to_contain_text("0 nya poster")
        expect(fill).not_to_be_visible()
        dialog.get_by_role("button", name="Avbryt").click()
        self.assertEqual(self.errors, [])

    def test_credit_purchase_not_in_payments(self):
        p = self.page(1440, 900)
        p.set_default_timeout(6500)
        self.setup_and_import(p)
        p.evaluate("""async () => {
          for(const row of [{kind:"bill", method:"kreditkort", label:"Köp på kredit"},
                         {kind:"card_invoice",label:"Faktura för kreditköp"}])
            await api("POST","/api/items",{year:2037,month:7,budget:41000,...row});
        }""")
        p.goto(self.base + "/#/manad/2037/7")
        expect(p.locator("h1.label")).to_have_text("Juli 2037")
        expect(p.locator(".hero .t-value").first).to_have_text("410,00 kr")
        expect(p.get_by_text("0 av 1 betalda", exact=True)).to_be_visible()
        expect(p.get_by_label("Budget Köp på kredit", exact=True)).to_be_visible()
        p.get_by_role("button", name="Obetalda", exact=True).click()
        expect(p.get_by_label("Budget Köp på kredit", exact=True)).to_have_count(0)
        p.get_by_role("checkbox", name="Betald: Faktura för kreditköp", exact=True).check()
        expect(p.locator(".hero .t-value").first).to_have_text("0,00 kr")
        expect(p.get_by_text("1 av 1 betalda", exact=True)).to_be_visible()
        self.assertEqual(self.errors, [])

    def test_merge_asks_about_changed_cell(self):
        import io
        import openpyxl
        p = self.page(390, 844)
        p.set_default_timeout(7000)
        self.setup_and_import(p)
        book = openpyxl.load_workbook(XLSX)
        book["1"]["G2"] = "Ny avgift"
        book["1"]["H2"] = 310
        buf = io.BytesIO()
        book.save(buf)
        p.get_by_label("Välj Excel-fil").set_input_files({
            "name": "prov.xlsx", "buffer": buf.getvalue(),
            "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"})
        p.get_by_label("År för månadsbladen 1–12").fill("2025")
        p.get_by_role("button", name="Förhandsgranska").click()
        p.get_by_label("Januari (", exact=False).select_option("merge")
        choice = p.locator("tr").filter(has_text="Ny avgift").locator("select").first
        expect(choice).to_have_value("stop")
        choice.select_option("add")
        sql = "SELECT COUNT(*) FROM items WHERE label='Ny avgift'"
        self.assertEqual(self.conn.execute(sql).fetchone()[0], 0)
        self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        p.get_by_role("button", name="Importera", exact=True).click()
        expect(p.get_by_role("dialog", name="Rader som inte lades till")).to_be_visible()
        self.assertEqual(self.conn.execute(sql).fetchone()[0], 1)
        self.assertEqual(self.errors, [])

    def test_income_tab(self):
        p = self.page(1440, 900)
        p.set_default_timeout(5000)
        self.setup_and_import(p)
        p.goto(self.base + "/#/manad/2025/1")
        expect(p.locator("h1.label")).to_have_text("Januari 2025")
        expect(p.get_by_label("Budget Barnbidrag")).to_have_count(0)
        expect(p.locator("#tabs a").first).to_have_text("Inkomster")
        gross = p.get_by_label("Bruttolön", exact=True)
        gross.fill("42345")
        gross.press("Enter")
        expect(gross).to_have_value("42\u00a0345,00")
        expect(p.locator(".income-grid")).to_contain_text("32 000,00 kr")
        salary = p.get_by_label("Lön efter skatt", exact=True)
        salary.fill("31000")
        salary.press("Enter")
        expect(p.locator(".income-grid")).to_contain_text("33 000,00 kr")
        for label in ("Underhållstöd", "Underhållsstöd"):
            p.evaluate("""label=>api("POST","/api/items",{year:2025,month:1,kind:"benefit",label,budget:0})""", label)
        p.get_by_role("button", name="Obetalda", exact=True).click()
        p.get_by_role("link", name="Inkomster", exact=True).click()
        expect(p.locator("h1.label")).to_have_text("Januari 2025")
        expect(p.get_by_label("Budget Lön (netto)")).to_have_value("31\u00a0000,00")
        expect(p.locator("table.items:visible tbody tr")).to_have_count(3)
        p.locator(".inactive-income > summary").click()
        expect(p.locator(".inactive-income .row > button").filter(has_text="Underhåll")).to_have_count(1)
        p.get_by_role("button", name="Underhållsstöd", exact=True).click()
        p.locator("dialog").get_by_label("Budget", exact=True).fill("245")
        p.locator("dialog").get_by_role("button", name="Spara").click()
        expect(p.locator(".income-grid")).to_contain_text("33 245,00 kr")
        expect(p.locator("table.items:visible tbody tr")).to_have_count(4)
        shot(p, "inkomster-1440.png")
        p.get_by_role("button", name="Detaljer för Underhåll").click()
        p.get_by_role("button", name="Inaktivera", exact=True).click()
        p.get_by_role("button", name="Sätt till 0 kr").click()
        expect(p.locator(".income-grid")).to_contain_text("33 000,00 kr")
        p.get_by_label("Utfall Lön (netto)").fill("31800")
        p.get_by_label("Utfall Lön (netto)").press("Enter")
        expect(p.locator(".income-grid")).to_contain_text("33 800,00 kr")
        p.get_by_role("link", name="Månad", exact=True).click()
        expect(salary).to_have_value("31\u00a0800,00")
        expect(p.locator(".income-grid")).to_contain_text("Lön efter skatt · utfall")
        self.assertEqual(self.errors, [])

    def test_groups_and_navigation(self):
        p = self.page(390, 844, has_touch=True)
        p.set_default_timeout(5000)
        self.setup_and_import(p)
        p.goto(self.base + "/#/manad/2025/1")
        fixed = p.get_by_role("region", name="Fasta räkningar", exact=True)
        expect(fixed.locator("summary")).to_contain_text("11 000,00 kr")
        for title in ("Fasta räkningar", "Lån", "Kortabonnemang", "Autogiro", "Sparande"):
            group = p.get_by_role("region", name=title, exact=True)
            group.locator("summary").tap()
            expect(group.locator(".mlist")).to_be_hidden()
            expect(group.locator(".tot")).to_be_visible()
        p.reload()
        expect(fixed.locator("summary")).to_be_visible()
        expect(fixed.locator(".mlist")).to_be_hidden()
        for name in ("Lån", "Kortabonnemang", "Autogiro", "Sparande"):
            expect(p.get_by_role("region", name=name, exact=True).locator(".mlist")).to_be_hidden()
        shot(p, "grupper-390.png")
        p.locator(".months button").nth(1).tap()
        expect(p.locator("h1.label")).to_have_text("Februari 2025")
        expect(fixed.locator(".mlist")).to_be_hidden()
        fixed.locator("summary").tap()
        expect(fixed.locator(".mlist")).to_be_visible()
        p.get_by_role("link", name="Inkomster", exact=True).tap()
        expect(p.locator(".inactive-income")).to_be_visible()
        expect(p.locator("h1.label")).to_have_text("Februari 2025")
        p.get_by_role("button", name="Nästa månad").tap()
        expect(p.locator("h1.label")).to_have_text("Mars 2025")
        for width in (320,390,768,1440):
            p.set_viewport_size({"width":width,"height":844})
            self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            if width == 390:
                shot(p, "inkomster-390.png")
        p.get_by_label("Välj år", exact=True).select_option("2030")
        expect(p.locator("h1.label")).to_have_text("Mars 2030")
        p.get_by_role("button", name="Skapa tom månad").click()
        p.get_by_role("button", name="Skapa månad").click()
        expect(p.locator(".inactive-income")).to_be_visible()
        p.get_by_role("link", name="Månad", exact=True).click()
        expect(p.locator("h1.label")).to_have_text("Mars 2030")
        salary = p.get_by_label("Lön efter skatt", exact=True)
        salary.fill("25000")
        salary.press("Enter")
        expect(p.locator(".income-grid")).to_contain_text("25 000,00 kr")
        p.evaluate('() => api("POST","/api/items",{year:2030,month:3,label:"Extralön",kind:"net_salary",budget:10000})')
        p.reload()
        expect(p.locator(".income-grid")).to_contain_text("25 100,00 kr")
        expect(salary).to_have_count(0)
        p.locator(".income-grid a").first.click()
        expect(p.locator("table.items:visible tbody tr")).to_have_count(2)
        self.assertEqual(self.errors, [])

    def test_skip_closed_group_and_copy_from_incomes(self):
        p = self.page(1440, 900)
        p.set_default_timeout(5000)
        self.setup_and_import(p)
        p.goto(self.base + "/#/manad/2025/12")
        p.get_by_role("region", name="Lån", exact=True).locator("summary").press("Enter")
        expect(p.get_by_label("Budget Billån")).to_be_hidden()
        p.get_by_label("Budget Tandvård").press("Enter")
        expect(p.get_by_label("Budget Streaming")).to_be_focused()
        p.keyboard.press("Shift+Enter")
        expect(p.get_by_label("Budget Tandvård")).to_be_focused()
        p.get_by_role("link", name="Inkomster", exact=True).click()
        p.get_by_role("button", name="Kopiera hela månaden till januari").click()
        expect(p.locator("dialog")).to_contain_text("December 2025 → Januari 2026")
        expect(p.locator(".planline").filter(has_text="Hyra")).to_be_visible()
        p.get_by_role("button", name="Skapa månad").click()
        expect(p.locator("h1.label")).to_have_text("Januari 2026")
        expect(p.locator(".inactive-income")).to_be_visible()
        expect(p.get_by_role("button", name="Ångra kopiering")).to_be_visible()
        self.assertEqual(self.errors, [])
