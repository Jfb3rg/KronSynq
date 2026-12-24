"""Ändrad Excel-layout, sammanfogning, tomma blad och betalsätt. Alla belopp och namn är påhittade."""
import re
import unittest

import openpyxl

from app import calc, db, planning, xlsx_export, xlsx_import
from app.xlsx_util import save_with_cache
from tests.helpers import PASSWORD, XLSX, ServerMixin, TempDataMixin, kr

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

CELL = re.compile(r"(?<![A-Za-z'!])([A-Z]{1,2})(\d+)\b")


def book(*sheets):
    """Den fiktiva arbetsboken med bara de angivna månadsbladen."""
    wb = openpyxl.load_workbook(XLSX)
    for name in list(wb.sheetnames):
        if name not in sheets:
            del wb[name]
    return wb


def shift(ws, row, count=1):
    """Infoga (count > 0) eller ta bort (count < 0) rader och räkna om formlerna som Excel gör."""
    if count > 0:
        ws.insert_rows(row, count)
    else:
        ws.delete_rows(row, -count)

    def move(m):
        n = int(m.group(2))
        return m.group(1) + str(n + count if n >= row else n)
    for line in ws.iter_rows():
        for c in line:
            if isinstance(c.value, str) and c.value.startswith("="):
                c.value = CELL.sub(move, c.value)


class Base(TempDataMixin, unittest.TestCase):
    def preview(self, wb, year=2025, mapping=None):
        return xlsx_import.analyze(save_with_cache(wb), year, mapping, "fiktiv.xlsx", self.conn)

    def commit(self, p, strategy=None, **decisions):
        strategies = {str(m["month"]): strategy for m in p["months"]} if strategy else None
        with db.tx(self.conn):
            return xlsx_import.commit(self.conn, p, decisions, strategies)[1]

    def load(self, wb, year=2025, strategy=None, choices=None):
        with db.tx(self.conn):
            p = self.preview(wb, year)
            strategies = {str(m["month"]): strategy for m in p["months"]} if strategy else None
            return xlsx_import.commit(self.conn, p, choices, strategies)[1]

    def summary(self, year=2025, month=1):
        return calc.month_summary(self.conn, year, month)[2]

    def items(self, year=2025, month=1):
        return calc.load_month(self.conn, year, month)[1]

    def named(self, label, year=2025, month=1):
        return [i for i in self.items(year, month) if i["label"] == label]

    def flags(self, p, *types):
        return [f for f in p["flags"] if f["type"] in types]

    def assert_blocked(self, p, strategy=None, **decisions):
        dump = list(self.conn.iterdump())
        with self.assertRaises(xlsx_import.ImportFailure):
            self.commit(p, strategy, **decisions)
        self.assertEqual(list(self.conn.iterdump()), dump, "stoppad import får inte skriva något")


class Layout(Base):
    def check_shift(self, row, count):
        plain, moved = book("3"), book("3")
        # Skriv in ett känt belopp på bladets sista raden i varje grupp, så att kanterna också prövas.
        for wb in (plain, moved):
            ws = wb["3"]
            ws["G32"], ws["H32"], ws["K30"], ws["L30"] = "Sista fasta", 10, "Sista abonnemang", 20
            ws["N30"], ws["O30"], ws["B14"], ws["C14"] = "Sista autogiro", 30, "Sista inkomst", 40
            ws["N15"], ws["O15"], ws["G15"], ws["H15"] = "Sista skulden", 50, "Kontaktlinser", 60
        shift(moved["3"], row, count)
        a, b = self.preview(plain), self.preview(moved)
        ma, mb = a["months"][0], b["months"][0]
        self.assertEqual(mb["fields"], ma["fields"])
        self.assertEqual(mb["proposal"], ma["proposal"])
        for x, y in ((ma["items"], mb["items"]), (ma["debts"], mb["debts"])):
            strip = [[(i["label"], i.get("kind"), i.get("amount", i.get("balance"))) for i in rows] for rows in (x, y)]
            self.assertEqual(*strip)
        self.assertEqual({(c["label"], c["legacy"]) for c in mb["comparison"]},
                         {(c["label"], c["legacy"]) for c in ma["comparison"]})
        self.assertFalse(self.flags(b, "layout", "extra_row", "outside_sum"))
        self.assertTrue(self.flags(b, "moved_row"))
        self.assertEqual([f["default"] for f in self.flags(b, "review")], ["reserve_payment"] * 2)

    def test_infogad_rad_var_som_helst_ger_samma_resultat(self):
        for row in range(1, 34):
            for count in (1, 3):
                with self.subTest(rad=row, antal=count):
                    self.check_shift(row, count)

    def test_borttagen_tom_rad(self):
        self.check_shift(12, -1)

    def test_infogad_rad_10_vid_import(self):
        self.load(book("1"), 2025)
        wb = book("1")
        shift(wb["1"], 10)
        wb["1"]["G10"], wb["1"]["H10"] = "Ny avgift", 900
        self.load(wb, 2026)
        a, b = self.summary(2025), self.summary(2026)
        self.assertEqual(b["allocs"], {"transport": kr(2000), "tax": kr(500), "other": 0})
        self.assertEqual(b["disposable"], a["disposable"] - kr(900))
        self.assertEqual(b["living_budget"], kr(10000))

    def test_c15_ny_inkomst_i_summans_omrade(self):
        wb = book("1")
        shift(wb["1"], 14)
        wb["1"]["B15"], wb["1"]["C15"] = "Extra inkomst", 500
        self.assertEqual(wb["1"]["C16"].value, "=SUM(C4:C15)")
        self.load(wb)
        self.assertEqual(self.summary()["income_total"], kr(32500))

    def test_c15_utanfor_summans_omrade_kraver_val(self):
        wb = book("1")
        shift(wb["1"], 15)  # raden hamnar mellan sista inkomsten och summan
        wb["1"]["B15"], wb["1"]["C15"] = "Extra inkomst", 500
        p = self.preview(wb)
        flag, = self.flags(p, "extra_row")
        self.assertEqual((flag["ref"], flag["default"]), ("C15", "stop"))
        self.assert_blocked(p)
        self.commit(p, **{flag["id"]: "other_income"})
        self.assertEqual(self.summary()["income_total"], kr(32500))

    def test_c15_overskriven_summa_kraver_val(self):
        for choice, total in (("other_income", 32500), ("ignore", 32000)):
            wb = book("1")
            wb["1"]["B15"], wb["1"]["C15"] = "Extra inkomst", 500
            year = 2025 + (choice == "ignore")
            p = self.preview(wb, year)
            flag, = self.flags(p, "extra_row")
            self.assert_blocked(p)
            self.commit(p, **{flag["id"]: choice})
            self.assertEqual(self.summary(year)["income_total"], kr(total))

    def test_c15_inskriven_summa_ar_ingen_inkomst(self):
        for label in ("Summa inkomster", None):
            wb = book("1")
            wb["1"]["B15"], wb["1"]["C15"] = label, 32000
            p = self.preview(wb)
            self.assertFalse(self.flags(p, "extra_row", "layout"))
            self.assertEqual(p["months"][0]["proposal"]["income_total"], kr(32000))

    def test_summan_flyttad_utan_att_resten_flyttas(self):
        wb = book("1")
        ws = wb["1"]
        ws["B15"], ws["C15"], ws["B16"], ws["C16"] = "Extra inkomst", 500, "Summa inkomster", "=SUM(C4:C15)"
        ws["C19"] = "=C16-C18"
        p = self.preview(wb)
        comp = {c["ref"]: c for c in p["months"][0]["comparison"]}
        self.assertEqual({r: comp[r]["legacy"] for r in ("C16", "C18", "C19", "C21", "C24")},
                         {"C16": kr(32500), "C18": kr(15000), "C19": kr(17500), "C21": kr(15000), "C24": kr(5000)})
        self.assertFalse([c for c in comp.values() if c["diff"]])

    def test_osaker_etikett_stoppar(self):
        wb = book("1")
        shift(wb["1"], 10)
        wb["1"]["B23"] = "Resor"  # transportraden har bytt namn och plats
        p = self.preview(wb)
        flag, = self.flags(p, "layout")
        self.assert_blocked(p)
        self.assertEqual(p["months"][0]["fields"]["transport"], 0, "gissa aldrig ett belopp")
        mapped = self.preview(wb, mapping={"transport": {"row": 23}})
        self.assertFalse(self.flags(mapped, "layout"))
        self.commit(mapped)
        self.assertEqual(self.summary()["allocs"]["transport"], kr(2000))

    def test_tva_mojliga_transportrader_stoppar(self):
        wb = book("1")
        ws = wb["1"]
        ws["B22"], ws["C22"], ws["B30"], ws["C30"], ws["B31"], ws["C31"] = None, None, "Transport A", 700, "Transport B", 800
        p = self.preview(wb)
        self.assertEqual(len(self.flags(p, "layout")), 1)
        self.assert_blocked(p)

    def test_olika_summarader_stoppar(self):
        wb = book("1")
        wb["1"]["C17"] = "=SUM(C4:C16)"
        self.assert_blocked(self.preview(wb))

    def test_manuell_mappning_galler_alltid(self):
        wb = book("1")
        ws = wb["1"]
        ws["B30"], ws["C30"] = "Eget resebelopp", 1234
        p = self.preview(wb, mapping={"transport": {"row": 30}, "income": {"rows": [[4, 5]]}})
        m = p["months"][0]
        self.assertEqual(m["fields"]["transport"], kr(1234))
        self.assertEqual(m["proposal"]["income_total"], kr(31250))

    def test_dubbel_cellreferens_lases_en_gang(self):
        p = self.preview(book("1"), mapping={"transport": {"row": 23}, "tax": {"row": 23}})
        flag, = self.flags(p, "layout")
        self.assert_blocked(p)
        self.commit(p, **{flag["id"]: "accept"})
        self.assertEqual(self.summary()["allocs"], {"transport": kr(500), "tax": 0, "other": 0})

    def test_egna_fasta_rader_laser_inte_granskningen_dubbelt(self):
        p = self.preview(book("3"), mapping={"fixed": {"rows": [[2, 32]]}})
        self.assertEqual([i["ref"] for i in p["months"][0]["items"]].count("H14"), 1)
        self.assertFalse(self.flags(p, "layout"))


class SubscriptionMerge(Base):
    def test_other_group_needs_confirmation(self):
        self.conn.execute("INSERT INTO subscriptions(name,cycle,start_date,kind) VALUES('Streaming','year','2025-01-03','autogiro')")
        self.conn.execute("INSERT INTO sub_prices(sub_id,valid_from,amount) VALUES(1,'2025-01-03',?)", (kr(140),))
        calc.sync_subscriptions(self.conn, 2025, 1)
        p = self.preview(book("1"))
        flag, = self.flags(p, "merge_conflict")
        self.assertEqual(flag["ref"], "L2")
        self.assertIn("schemalagt abonnemang", flag["text"])
        self.assert_blocked(p, "merge")
        self.commit(p, "merge", **{flag["id"]: "skip"})
        self.assertEqual([i["budget"] for i in self.named("Streaming")], [kr(140)])


class Merge(Base):
    def setUp(self):
        super().setUp()
        self.load(book("1"))

    def moved(self):
        wb = book("1")
        ws = wb["1"]
        ws["G10"], ws["H10"], ws["G2"], ws["H2"] = "Hyra", 8200, "Ny avgift", 900
        return wb

    def test_ny_avgift_i_ateranvand_cell(self):
        out = self.load(self.moved(), strategy="merge")
        self.assertEqual((out["items"], len(self.named("Ny avgift")), len(self.named("Hyra"))), (1, 1, 1))
        self.assertEqual(self.summary()["bills"]["fixed"], kr(12900))
        self.assertEqual(out["ignored"], len(out["skipped_items"]))
        self.assertIn("H10", [x["ref"] for x in out["skipped_items"]])
        again = self.load(self.moved(), strategy="merge")
        self.assertEqual(again["items"], 0)

    def test_andringar_och_omdopning_bevaras(self):
        self.conn.execute("UPDATE items SET label='Boende', budget=?, paid=1 WHERE label='Hyra'", (kr(8100),))
        for wb in (book("1"), self.moved()):
            self.load(wb, strategy="merge")
            row, = self.named("Boende")
            self.assertEqual((row["budget"], row["paid"], len(self.named("Hyra"))), (kr(8100), 1, 0))
        self.assertEqual(len(self.named("Ny avgift")), 1)

    def test_bytt_namn_i_cellen_kraver_val(self):
        wb = book("1")
        wb["1"]["G2"], wb["1"]["H2"] = "Ny avgift", 900
        p = self.preview(wb)
        flag, = self.flags(p, "merge_conflict")
        self.assertIn("Hyra", flag["text"])
        self.assert_blocked(p, "merge")
        out = self.commit(p, "merge", **{flag["id"]: "skip"})
        self.assertEqual((out["items"], len(self.named("Hyra"))), (0, 1))
        self.commit(self.preview(wb), "merge", **{flag["id"]: "add"})
        self.assertEqual((len(self.named("Hyra")), len(self.named("Ny avgift"))), (1, 1))

    def test_konflikt_hindrar_inte_hoppa_over_eller_ersatt(self):
        wb = book("1")
        wb["1"]["G2"] = "Ny avgift"
        self.assertEqual(self.commit(self.preview(wb))["months_skipped"], [1])
        self.commit(self.preview(wb), "replace")
        self.assertEqual((len(self.named("Hyra")), len(self.named("Ny avgift"))), (0, 1))

    def test_borttagen_post_aterkommer_inte_tyst(self):
        self.conn.execute("DELETE FROM items WHERE label='El'")
        p = self.preview(book("1"))
        flag, = self.flags(p, "merge_conflict")
        self.assertEqual(flag["ref"], "H3")
        self.assert_blocked(p, "merge")

    def test_fler_rader_med_samma_namn_kraver_val(self):
        wb = book("1")
        wb["1"]["G10"], wb["1"]["H10"] = "Hemförsäkring", 111
        p = self.preview(wb)
        flag, = self.flags(p, "merge_conflict")
        self.assertEqual(flag["ref"], "H10")
        self.commit(p, "merge", **{flag["id"]: "add"})
        self.assertEqual(sorted(i["budget"] for i in self.named("Hemförsäkring")), [kr(111), kr(300)])

    def test_omdopt_och_flyttad_i_excel_kraver_val(self):
        wb = book("1")
        ws = wb["1"]
        ws["G2"], ws["H2"], ws["G12"], ws["H12"] = None, None, "Månadsavgift bostad", 8200
        p = self.preview(wb)
        self.assertEqual([f["ref"] for f in self.flags(p, "merge_conflict")], ["H12"])

    def test_forhandsgranskning_visar_varje_rad(self):
        p = self.preview(self.moved())
        rows = {r["ref"]: r["status"] for r in p["merge_plan"][0]["rows"]}
        self.assertEqual((rows["H2"], rows["H10"], rows["C22"]), ("new", "same", "same"))
        self.assertEqual(len(rows), 23)

    def test_angra_sammanfogning(self):
        before = self.items()
        self.load(self.moved(), strategy="merge")
        with db.tx(self.conn):
            xlsx_import.undo(self.conn, 2)
        self.assertEqual(self.items(), before)


class Empty(Base):
    def test_tomt_blad_hoppas_over(self):
        wb = book("1")
        wb.create_sheet("2")
        out = self.load(wb)
        self.assertEqual((out["months_empty"], out["months_created"]), ([2], 1))
        self.assertIsNone(calc.load_month(self.conn, 2025, 2)[0])
        planning.apply(self.conn, planning.preview(self.conn, (2025, 1), (2025, 2)))
        self.assertEqual(self.summary(month=2)["extra"], kr(4500))

    def test_mall_med_etiketter_och_formler_hoppas_over(self):
        wb = book("1", "2")
        for line in wb["2"].iter_rows():
            for c in line:
                if isinstance(c.value, (int, float)):
                    c.value = None
        p = self.preview(wb)
        self.assertEqual((p["counts"]["months"], p["counts"]["items"]), (1, 20))
        self.assertFalse([f for f in p["flags"] if f["type"] == "empty_value" and f["sheet"] == "2"])
        self.assertEqual(self.commit(p)["months_empty"], [2])

    def test_uttrycklig_nolla_ar_underlag(self):
        for cell in ("C20", "H2", "C22", "C2"):
            wb = openpyxl.Workbook()
            wb.active.title = "2"
            wb["2"]["B2"], wb["2"]["B20"], wb["2"]["B22"], wb["2"]["G2"] = "Bruttolön", "Levnadsbudget", "Transport", "Hyra"
            wb["2"][cell] = 0
            self.assertFalse(self.preview(wb)["months"][0]["empty"], cell)

    def test_tomt_blad_ersatter_inte_befintlig_manad(self):
        self.load(book("1"))
        wb = openpyxl.Workbook()
        wb.active.title = "1"
        self.load(wb, strategy="replace")
        self.assertEqual(self.summary()["disposable"], kr(14500))
        out = self.load(wb, 2026, choices={"empty_month:1:A1": "import"})
        self.assertEqual(out["months_created"], 1)

    def test_egen_export_skapar_inte_tomma_manader(self):
        self.load(book("1"))
        p = xlsx_import.analyze(xlsx_export.build(self.conn, 2025), 2030, None, "export.xlsx", self.conn)
        out = self.commit(p)
        self.assertEqual((out["months_created"], out["months_empty"]), (1, list(range(2, 13))))
        self.assertEqual(self.conn.execute("SELECT count(*) FROM months WHERE year=2030").fetchone()[0], 1)

    def test_transport_noll_eller_tom(self):
        for year, value, expected in ((2025, 0, [0]), (2026, None, []), (2027, 5, [500])):
            wb = book("1")
            wb["1"]["C22"] = value
            self.load(wb, year)
            account = db.reserve_id(self.conn, "transport")
            self.assertEqual([i["budget"] for i in self.items(year) if i["account_id"] == account], expected)


class Methods(Base):
    """Egen export efterliknas här, så att provet gäller importen oberoende av exportkoden."""

    def export(self):
        wb = book("1")
        ws = wb["1"]
        ws["R1"], ws["AA1"], ws["AB1"], ws["AC1"] = ("Typ för fast utgift", "Betalsätt fasta", "Betalsätt abonnemang",
                                                     "Betalsätt autogiro")
        ws["AA2"], ws["AA3"], ws["AB2"], ws["AC20"], ws["AC23"] = "e-faktura", "kreditkort", "kreditkort", "autogiro", "kort"
        return wb

    def test_betalsatt_pa_ratt_rad(self):
        p = self.preview(self.export())
        self.assertFalse([u for u in p["unmapped"] if u["ref"].startswith("A")])
        self.commit(p)
        got = {i["label"]: i["method"] for i in self.items()}
        self.assertEqual([got[k] for k in ("Hyra", "El", "Bredband", "Streaming", "Gym", "Sparkonto buffert", "Hemlarm",
                                           "Fondspar")],
                         ["e-faktura", "kreditkort", "", "kreditkort", "", "autogiro", "kort", ""])
        flow = self.summary()["cashflow"]
        self.assertEqual((flow["on_credit_card"], flow["bills_from_bank"]), (kr(829), kr(15000 - 829)))

    def test_betalsatt_foljer_flyttad_rad(self):
        for year, row in ((2025, 1), (2026, 3), (2027, 21)):
            wb = self.export()
            wb["1"]["G1"], wb["1"]["K1"], wb["1"]["N1"] = "Fasta räkningar", "Abonnemang", "Skuldsaldon"
            shift(wb["1"], row)
            p = self.preview(wb, year)
            self.assertFalse(self.flags(p, "method_check", "empty_value", "debt_incomplete"))
            self.commit(p)
            got = {i["label"]: i["method"] for i in self.items(year)}
            self.assertEqual((got["El"], got["Hemlarm"], got["Hyra"]), ("kreditkort", "kort", "e-faktura"))
            self.assertEqual(self.summary(year)["cashflow"]["on_credit_card"], kr(829))

    def test_utan_rubrik_eller_okant_varde(self):
        self.load(book("1"))
        self.assertEqual(self.named("Hemlarm")[0]["method"], "autogiro")
        wb = self.export()
        wb["1"]["AA2"], wb["1"]["AA12"] = "guldtackor", "kort"
        p = self.preview(wb, 2026)
        self.assertEqual([f["ref"] for f in self.flags(p, "method_check")], ["AA2", "AA12"])
        self.commit(p)
        self.assertEqual(self.named("Hyra", 2026)[0]["method"], "")


class Api(ServerMixin, unittest.TestCase):
    def test_val_via_api(self):
        self.c.setup()
        first = book("1")
        second = book("1")
        second["1"]["G2"], second["1"]["H2"] = "Ny avgift", 900

        def send(wb, **body):
            status, p, _ = self.c.req("POST", "/api/import/preview?year=2025", raw=save_with_cache(wb))
            self.assertEqual(status, 200, p)
            chosen = {f["id"]: f["default"] for f in p["flags"] if f["options"]}
            chosen.update(body.pop("decisions", {}))
            return self.c.req("POST", "/api/import/commit", {"token": p["token"], "decisions": chosen, **body})[:2]
        self.assertEqual(send(first)[0], 200)
        status, answer = send(second, strategies={"1": "merge"})
        self.assertEqual(status, 400)
        self.assertIn("Hyra", answer["error"] if "error" in answer else str(answer))
        status, answer = send(second, strategies={"1": "merge"}, decisions={"merge_conflict:1:H2": "add"})
        self.assertEqual((status, answer["summary"]["items"]), (200, 1))


@unittest.skipIf(sync_playwright is None, "Playwright saknas")
class Ui(ServerMixin, unittest.TestCase):
    def test_sammanfoga_visar_och_loser_konflikt(self):
        with db.tx(self.conn):
            xlsx_import.commit(self.conn, xlsx_import.analyze(save_with_cache(book("1")), 2025, None, "a.xlsx", self.conn))
        wb = book("1")
        wb["1"]["G2"], wb["1"]["H2"] = "Ny avgift", 900
        wb.create_sheet("2")
        errors = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            p = browser.new_page(viewport={"width": 390, "height": 844})
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto(self.base + "/")
            p.get_by_label("Användarnamn").fill("testare")
            p.get_by_label("Lösenord (minst 10 tecken)").fill(PASSWORD)
            p.get_by_label("Upprepa lösenord").fill(PASSWORD)
            p.get_by_role("button", name="Skapa konto och logga in").click()
            p.wait_for_selector("#main h1")
            p.goto(self.base + "/#/import")
            p.get_by_label("Välj Excel-fil").set_input_files(
                {"name": "b.xlsx", "mimeType": "application/octet-stream", "buffer": save_with_cache(wb)})
            p.get_by_label("År för månadsbladen 1–12").fill("2025")
            p.get_by_role("button", name="Förhandsgranska").click()
            p.wait_for_selector("#imp-compare table")
            expect(p.get_by_text("Blad 2: inga angivna belopp.")).to_be_visible()
            expect(p.get_by_text("Sammanfoga: osäkra poster")).to_have_count(0)
            p.get_by_label("Januari (22 poster)").select_option("merge")
            card = p.locator("details.card", has_text="Sammanfoga: osäkra poster")
            expect(card).to_contain_text("cellen innehöll tidigare 'Hyra'")
            expect(p.get_by_text("0 nya, 21 finns redan, 1 att välja")).to_be_visible()
            p.wait_for_selector("#imp-compare table")
            self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)
            p.get_by_role("button", name="Importera", exact=True).click()
            expect(p.get_by_text("Importen stoppades.")).to_be_visible()
            card.locator(".flagtable select").select_option("add")
            p.get_by_role("button", name="Importera", exact=True).click()
            expect(p.get_by_role("dialog", name="Rader som inte lades till")).to_contain_text("finns redan som 'El'")
            browser.close()
        self.assertEqual(errors, [])
        labels = [i["label"] for i in calc.load_month(self.conn, 2025, 1)[1]]
        self.assertEqual((labels.count("Hyra"), labels.count("Ny avgift")), (1, 1))


if __name__ == "__main__":
    unittest.main()
