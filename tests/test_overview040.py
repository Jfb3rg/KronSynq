"""År, Skulder & sparande och Abonnemang i 0.4.0. Enbart fiktiva uppgifter på isolerad server."""
import unittest

from tests import test_ui
from tests.helpers import PASSWORD, ServerMixin, kr
from tests.test_calc import add

# Fångar anropen till månadsvyns länkfunktion, som har egna prov.
RECORD = "() => { window.calls=[]; window.openBudgetRow=(...a)=>{window.calls.push(a);}; }"


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class OverviewTest(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.pw = test_ui.sync_playwright().start()
        self.addCleanup(self.pw.stop)
        self.browser = self.pw.chromium.launch()
        self.addCleanup(self.browser.close)
        self.errors = []

    def open(self, view, width=1440):
        p = self.browser.new_context(viewport=dict(width=width, height=850), locale="sv-SE").new_page()
        p.set_default_timeout(6000)
        p.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        p.goto(self.base + "/#/" + view)
        p.get_by_label("Användarnamn").fill("testare")
        p.get_by_label("Lösenord", exact=True).fill(PASSWORD)
        p.get_by_role("button", name="Logga in").click()
        test_ui.expect(p.locator("#main h1").first).to_be_visible()
        return p

    def fits(self, p):
        for width in (320, 390, 768, 1440):
            p.set_viewport_size(dict(width=width, height=850))
            for theme in ("light", "dark"):
                p.emulate_media(color_scheme=theme)
                self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, theme))

    def test_year_total_is_frozen_and_comparison_never_same_year(self):
        for year in (2031, 2032):
            for month in range(1, 13):
                add(self.conn, year, month, "net_salary", "Lön", kr(30000)+25)
        p = self.open("ar/2031/2032")
        test_ui.expect(p.get_by_role("heading", name="Jämförelse 2031 mot 2032")).to_be_visible()
        p.get_by_label("År", exact=True).select_option("2032")
        test_ui.expect(p).to_have_url(self.base + "/#/ar/2032")
        test_ui.expect(p.get_by_label("Jämför med år")).to_have_value("")
        test_ui.expect(p.get_by_role("heading", name="Jämförelse")).to_have_count(0)
        p.goto(self.base + "/#/ar/2031/2031")
        test_ui.expect(p).to_have_url(self.base + "/#/ar/2031")
        # Adressen normaliseras före nätverksanropet. Mät först när tabellen för det nya året är på plats.
        test_ui.expect(p.get_by_role("link", name="Öppna januari 2031")).to_be_visible()
        test_ui.expect(p.get_by_role("heading", name="Jämförelse")).to_have_count(0)
        self.fits(p)
        p.set_viewport_size(dict(width=390, height=850))
        test_ui.shot(p, "ar040.png")
        for width in (320, 390):
            p.set_viewport_size(dict(width=width, height=850))
            inside = """e=>{const a=e.getBoundingClientRect(), w=e.closest('.tablewrap').getBoundingClientRect();
                return a.left>=w.left && a.right<=w.right+1}"""
            self.assertTrue(p.locator("td.year-total").first.evaluate(inside))
            gap = p.locator(".year-table tbody tr").first.evaluate(
                "e=>e.lastChild.getBoundingClientRect().left-e.firstChild.getBoundingClientRect().right")
            self.assertGreater(gap, 60, "minst en månad ska synas mellan de frysta kolumnerna")
            first = p.locator(".year-wrap tbody tr").first
            test_ui.expect(first.locator(".year-total")).to_have_text("360 003")
            test_ui.expect(first.locator(".cell").first).to_have_text("30 000,25")
            self.assertTrue(first.evaluate("""e => {
                if ([...e.querySelectorAll(".amt")].some(a=>a.getClientRects().length!==1 ||
                    getComputedStyle(a).whiteSpace!=="nowrap")) return false;
                const [label, jan] = e.cells, total = e.lastElementChild;
                return jan.getBoundingClientRect().left >= label.getBoundingClientRect().right-1 &&
                    jan.getBoundingClientRect().right <= total.getBoundingClientRect().left+1;
            }"""), f"Januaribeloppet ska synas i sin helhet vid {width} px")
        self.assertEqual(self.errors, [])

    def test_year_rows_with_keyboard(self):
        rent = add(self.conn, 2031, 2, "bill", "Hyra", kr(7300))
        film = add(self.conn, 2031, 2, "card_sub", "Film", kr(99))
        add(self.conn, 2031, 2, "net_salary", "Lön", kr(30000))
        p = self.open("ar/2031")
        p.evaluate(RECORD)
        for metric, label, key in (("Fasta räkningar", "Hyra", "Enter"), ("Abonnemang", "Film", "Space"),
                                   ("Nettoinkomster", "Lön", "Enter")):
            row = p.locator(".year-table tbody tr").filter(has=p.get_by_text(metric, exact=True))
            row.locator(".year-total").focus()
            p.keyboard.press(key)
            item = p.locator("dialog").get_by_role("button", name=f"Öppna {label} i februari 2031")
            item.focus()
            p.keyboard.press(key)
            test_ui.expect(p.locator("dialog")).to_have_count(0)
        calls = p.evaluate("window.calls")
        self.assertEqual([c[:2] for c in calls], [[2031, 2]] * 3)
        self.assertEqual([c[2]["kind"] for c in calls], ["bill", "card_sub", "net_salary"])
        self.assertEqual([c[2]["id"] for c in calls[:2]], [rent, film])
        self.assertEqual([c[2].get("section") for c in calls], [None, "subs", None])
        self.assertEqual(self.errors, [])

    def test_month_heading_shows_whole_budget(self):
        add(self.conn, 2031, 2, "bill", "Hyra", kr(7300))
        add(self.conn, 2031, 2, "bill", "El", kr(400), paid=1)
        p = self.open("manad/2031/2")
        p.get_by_role("button", name="Betalda", exact=True).click()
        test_ui.expect(p.get_by_label("Budget Hyra")).to_have_count(0)
        p.get_by_role("button", name="Kassaflöde").click()
        p.goto(self.base + "/#/ar/2031")
        p.get_by_role("link", name="Öppna februari 2031").click()
        test_ui.expect(p).to_have_url(self.base + "/#/manad/2031/2")
        test_ui.expect(p.get_by_label("Budget Hyra")).to_be_visible()
        test_ui.expect(p.get_by_label("Budget El")).to_be_visible()
        self.assertEqual(self.errors, [])

    def test_savings_and_balances_are_separate(self):
        add(self.conn, 2031, 3, "savings_transfer", "Reskassa", kr(83))
        aid = self.conn.execute("INSERT INTO accounts(name,kind,opening,opening_year,opening_month) "
                                "VALUES('Sommar','savings',?,2031,1)", (kr(500),)).lastrowid
        self.conn.execute("INSERT INTO accounts(name,kind,purpose) VALUES('Fondkonto','savings','isk')")
        add(self.conn, 2031, 3, "savings_transfer", "Stuga", kr(40), paid=1, account_id=aid)
        p = self.open("konton/2031/3")
        panel = p.locator(".savings-overview")
        test_ui.expect(panel.get_by_role("heading", name="Hela året")).to_be_visible()
        test_ui.expect(panel.locator(".saving-row").filter(has_text="Stuga")).to_contain_text(
            "Kontots saldo efter mars 540,00 kr")
        for title, name in (("Sparkonton och bankkonton", "Sommar"), ("ISK och fonder", "Fondkonto")):
            group = p.get_by_role("region", name=title)
            test_ui.expect(group).to_contain_text(name)
        isk = p.get_by_role("region", name="ISK och fonder").get_by_role("row").filter(has_text="Fondkonto")
        test_ui.expect(isk).to_contain_text("okänt")
        test_ui.expect(isk).not_to_contain_text("0,00")
        test_ui.expect(p.get_by_role("region", name="Reserver")).not_to_contain_text("Sommar")
        self.fits(p)
        test_ui.shot(p, "konton040.png")
        row = panel.locator(".saving-row").filter(has_text="Reskassa")
        button = row.get_by_role("button", name="Välj sparkonto")
        test_ui.expect(button).to_have_text("Välj sparkonto")
        button.click()
        p.locator("dialog").get_by_label("Till sparkonto").select_option(label="Sommar (Sparkonto)")
        p.locator("dialog").get_by_role("button", name="Spara", exact=True).click()
        test_ui.expect(row).to_contain_text("Till Sommar")
        self.assertEqual(self.errors, [])

    def test_archive_loan_needs_confirmation_and_can_be_undone(self):
        did = self.conn.execute("INSERT INTO debts(name,kind,opening,opening_year,opening_month) "
                                "VALUES('Provlån','loan',?,2031,1)", (kr(900),)).lastrowid
        archived = lambda: self.conn.execute("SELECT archived FROM debts WHERE id=?", (did,)).fetchone()[0]
        p = self.open("konton/2031/3")
        loans = p.get_by_role("region", name="Lån och krediter")

        def archive(choice):
            loans.get_by_role("row").filter(has_text="Provlån").get_by_role("button", name="Ändra").click()
            p.get_by_role("dialog", name="Provlån", exact=True).get_by_role("button", name="Arkivera").click()
            p.get_by_role("dialog", name="Arkivera Provlån?").get_by_role("button", name=choice).click()

        archive("Avbryt")
        self.assertEqual(archived(), 0)
        p.get_by_role("dialog", name="Provlån", exact=True).get_by_role("button", name="Avbryt").click()
        # Lånet saknar poster under året och försvinner då ur listan. Återställning ska ändå gå.
        archive("Arkivera")
        done = p.get_by_role("dialog", name="Skulden är arkiverad")
        test_ui.expect(done).to_be_visible()
        self.assertEqual(archived(), 1)
        done.get_by_role("button", name="Återaktivera").click()
        test_ui.expect(loans).to_contain_text("Provlån")
        self.assertEqual(archived(), 0)
        # Även utan månadsrader går det att hitta lånet efter omladdning.
        archive("Arkivera")
        done.get_by_role("button", name="Klar").click()
        p.reload()
        loans.get_by_text("Arkiverade lån utan poster", exact=False).click()
        loans.get_by_role("button", name="Återaktivera Provlån").click()
        test_ui.expect(loans.get_by_role("row").filter(has_text="Provlån")).to_be_visible()
        # Med en post under året ligger det arkiverade lånet kvar med egen knapp.
        add(self.conn, 2031, 2, "debt_payment", "Provlån", kr(50), debt_id=did, amort=kr(50), interest=0)
        archive("Arkivera")
        done.get_by_role("button", name="Klar").click()
        loans.get_by_role("button", name="Återaktivera Provlån").click()
        test_ui.expect(loans.get_by_role("button", name="Återaktivera Provlån")).to_have_count(0)
        self.assertEqual(archived(), 0)
        self.assertEqual(self.errors, [])

    def test_subscription_history_pause_and_link(self):
        for month in (1, 2, 8):
            add(self.conn, 2032, month, "card_sub", "Säsong", kr(80))
        for month in (1, 7):
            add(self.conn, 2032, month, "card_sub", "Halvårskort", kr(300))
        p = self.open("abonnemang/2032/8")
        history = p.locator(".sub-history tbody tr")
        test_ui.expect(history.filter(has_text="Säsong")).to_contain_text("Uppehåll mar–jul")
        test_ui.expect(history.filter(has_text="Halvårskort")).not_to_contain_text("Uppehåll")
        p.evaluate(RECORD)
        history.filter(has_text="Säsong").get_by_role("link").nth(1).click()
        self.assertEqual(p.evaluate("window.calls"),
                         [[2032, 2, dict(label="Säsong", kind="card_sub", section="subs")]])
        self.fits(p)
        self.assertEqual(self.errors, [])

    def test_links_open_the_row_despite_filter_and_cashflow(self):
        add(self.conn, 2032, 8, "card_sub", "Film", kr(80))
        add(self.conn, 2032, 8, "bill", "Hyra", kr(7300))
        p = self.open("manad/2032/8")
        p.get_by_role("button", name="Betalda", exact=True).click()
        p.get_by_role("button", name="Kassaflöde").click()
        p.goto(self.base + "/#/abonnemang/2032/8")
        p.locator(".sub-history tbody tr").get_by_role("link").click()
        test_ui.expect(p.get_by_label("Budget Film")).to_be_visible()
        p.get_by_role("button", name="Betalda", exact=True).click()
        p.goto(self.base + "/#/ar/2032")
        p.locator(".year-table td.year-total").nth(2).click()
        p.get_by_role("button", name="Öppna Hyra i augusti 2032").press("Enter")
        test_ui.expect(p.get_by_label("Budget Hyra")).to_be_visible()
        self.assertEqual(self.errors, [])

    def test_new_schedule_can_include_selected_month_only(self):
        add(self.conn, 2032, 8, "bill", "Hyra", kr(7300))
        p = self.open("abonnemang/2032/8")
        sent, synced = [], []

        def save(route):
            if route.request.method != "POST":
                return route.continue_()
            sent.append(route.request.post_data_json)
            count = int("include_period" in sent[-1])
            route.fulfill(json=dict(subscriptions=[], included_count=count))

        p.route("**/api/subscriptions", save)
        p.on("request", lambda r: "sync-subs" in r.url and synced.append(r.url))
        group = p.get_by_role("group", name="Nytt abonnemang")
        test_ui.expect(group.get_by_role("button")).to_have_count(2)
        dlg = p.locator("dialog")
        include = dlg.get_by_label("Lägg in betalningen i augusti 2032 direkt")
        for cycle, start, tick, expected in (("month", "2032-06-30", True, True), ("month", "2032-08-05", False, False),
                                             ("year", "2031-08-31", True, True), ("quarter", "2032-06-01", None, False)):
            with self.subTest(cycle=cycle, start=start, tick=tick):
                group.get_by_role("button", name="+ Nytt betalningsschema").click()
                dlg.get_by_label("Namn").fill("Provtjänst")
                dlg.get_by_label("Period").select_option(cycle)
                dlg.get_by_label("Start / första debitering").fill(start)
                dlg.get_by_label("Start / första debitering").dispatch_event("change")
                dlg.get_by_label("Pris").fill("90")
                if tick is None:
                    test_ui.expect(include).to_be_hidden()
                else:
                    test_ui.expect(include).to_be_checked()
                    include.set_checked(tick)
                dlg.get_by_role("button", name="Spara").click()
                test_ui.expect(dlg).to_have_count(0)
                self.assertEqual(sent[-1].get("include_period"), dict(year=2032, month=8) if expected else None)
        test_ui.expect(p.get_by_text("Schemat är sparat och betalningen ligger i augusti 2032.").first).to_be_visible()
        self.assertEqual(synced, [])
        self.assertEqual(self.errors, [])

    def test_included_schedule_leaves_other_schedules_alone(self):
        add(self.conn, 2032, 8, "bill", "Hyra", kr(7300))
        status, _, _ = self.c.req("POST", "/api/subscriptions", dict(
            name="Äldre schema", cycle="month", start_date="2032-01-05", amount=kr(50)))
        self.assertEqual(status, 200)
        p = self.open("abonnemang/2032/8")
        p.get_by_role("button", name="+ Nytt betalningsschema").click()
        dlg = p.locator("dialog")
        dlg.get_by_label("Namn").fill("Årsavgift")
        dlg.get_by_label("Period").select_option("year")
        dlg.get_by_label("Start / första debitering").fill("2032-08-12")
        dlg.get_by_label("Pris").fill("1 200")
        dlg.get_by_role("button", name="Spara").click()
        test_ui.expect(p.locator(".month-subs li")).to_have_count(1)
        test_ui.expect(p.locator(".month-subs li")).to_contain_text("Årsavgift")
        self.assertEqual([tuple(r) for r in self.conn.execute(
            "SELECT label,budget FROM items WHERE subscription_id IS NOT NULL")], [("Årsavgift", kr(1200))])
        self.fits(p)
        test_ui.shot(p, "abonnemang040.png")
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
