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
        p.get_by_role("button", name="Importera", exact=True).click()
        p.wait_for_selector("text=Importhistorik")
        p.wait_for_selector("text=ångrad", state="detached")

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
        p.get_by_role("button",name="Skapa januari").click()
        expect(p.locator(".planline").first).to_be_visible()
        p.get_by_role("button",name="Avbryt").click()
        p.get_by_role("button",name="Skapa januari").click()
        p.get_by_role("button",name="Skapa månad").click()
        expect(p.locator("h1.label")).to_have_text("Januari 2026")
        p.get_by_role("button",name="Obetalda",exact=True).click()
        expect(p.locator("table.items").first).to_be_visible()
        p.get_by_role("button",name="Ångra kopiering").click()
        p.get_by_role("button",name="Ångra",exact=True).click()
        expect(p.get_by_text("Ingen budget för januari 2026 ännu")).to_be_visible()
        self.assertEqual(self.errors,[])
