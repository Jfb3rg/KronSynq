"""Reserver i Excel: rätt konto vid import, återimport och export. Alla namn och belopp är påhittade."""
import io
import unittest

import openpyxl

from app import calc, db, xlsx_export, xlsx_import
from app.xlsx_util import RESERVE_TYPES, save_with_cache
from tests.helpers import ServerMixin, kr
from tests.test_excel_review import STOP, Base


class ReserveBase(Base):
    def setUp(self):
        super().setUp()
        self.tax, self.transport = (db.reserve_id(self.conn, p) for p in ("tax", "transport"))

    def book(self, h14=None, h15=None, transport=None, tax=None, tax_label="Skattereserv"):
        """Äldre mall utan tekniska kolumner. h14/h15: (etikett, belopp)."""
        wb = self.loans()
        ws = wb["1"]
        ws["B22"], ws["C22"], ws["B23"], ws["C23"] = "Transport", transport, tax_label, tax
        for row, cells in ((14, h14), (15, h15)):
            if cells:
                ws[f"G{row}"], ws[f"H{row}"] = cells
        return wb

    def review(self, label, row=14):
        p = self.preview(self.book(**{f"h{row}": (label, 900)}))
        flag, = self.flags(p, "review")
        return p, flag

    def payments(self, year=2025):
        return [(i["label"], i["budget"], i["account_id"], i["payment_class"])
                for i in self.items(year, kind="reserve_payment")]

    def sheet(self, year=2025, name="1", **kw):
        return openpyxl.load_workbook(io.BytesIO(xlsx_export.build(self.conn, year)), **kw)[name]


class LabelTest(ReserveBase):
    def test_fordonsskatt_och_linser_bevaras(self):
        for label in ("Fordonsskatt", "fordonsskatten", "Bilskatt", "Skatt för bilen", "Vägtrafikskatt",
                      "Fordonsskatt ur reserv", "Fordonsskatt (betald ur reserv)"):
            self.assertEqual(self.review(label)[1]["default"], "reserve_payment", label)
        for label in ("Linser", "Kontaktlinser", "Linser ur reserv"):
            self.assertEqual(self.review(label, 15)[1]["default"], "reserve_payment", label)
        self.commit(self.preview(self.book(("Fordonsskatt", 1500), ("Kontaktlinser", 600), 2000, 500)))
        self.assertEqual(self.payments(), [("Fordonsskatt", kr(1500), self.tax, "tax"),
                                           ("Kontaktlinser", kr(600), self.tax, "lenses")])
        self.assertEqual(self.items(kind="bill"), [])
        self.assertEqual({i["account_id"]: i["budget"] for i in self.items(kind="reserve_alloc")},
                         {self.transport: kr(2000), self.tax: kr(500)})

    def test_annan_skatt_blir_rakning(self):
        for label in ("Kvarskatt", "Restskatten", "Fastighetsskatt", "Förmånsskatt bil"):
            self.assertEqual(self.review(label)[1]["default"], "bill", label)
        self.commit(self.review("Kvarskatt")[0])
        self.assertEqual(self.payments(), [])
        self.assertEqual([(i["label"], i["account_id"]) for i in self.items(kind="bill")], [("Kvarskatt", None)])

    def test_oklara_etiketter_kraver_val(self):
        for label in ("Skatt", "Skatteverket", "Fordonsskatt och kvarskatt", "Fordonsskatt och linser",
                      "Bilservice ur reserv", "Kvarskatt ur skattereserv", "Kvarskatt ur Fordonsskatt & linser",
                      "Bilservice ur skattereserv eller transportreserv", "Kreditkortsfaktura / övrigt ur reserv"):
            p, flag = self.review(label)
            self.assertEqual((flag["default"], flag["options"][0]["value"]), (STOP, STOP), label)
            self.stopped(p, "Välj hantering")

    def test_reservdelar_och_transportstyrelsen_ar_ingen_reserv(self):
        for label in ("Reservdelar", "Transportstyrelsen", "Transport av möbler", "Övrig utgift"):
            self.assertEqual(self.review(label)[1]["default"], "bill", label)

    def test_bilservice_ur_transportreserv(self):
        before = self.state()
        for label in ("Bilservice ur transportreserv", "Bilservice ur transportreserven", "Bilservice från transport"):
            p, flag = self.review(label)
            self.assertEqual(flag["default"], "reserve_payment")
            self.assertIn("Transportreserv", self.label(flag, "reserve_payment"))
            batch, _ = self.commit(p)
            self.assertEqual(self.payments(), [(label, kr(900), self.transport, None)])
            self.conn.execute("UPDATE items SET paid=1")
            year = calc.year_summary(self.conn, 2025)
            self.assertEqual((year["tax_actual"], year["lenses_actual"]), (0, 0))
            self.conn.execute("UPDATE items SET paid=0")
            self.undo(batch)
            self.assertEqual(self.state(), before)

    def test_annan_skatt_i_c23_ar_ingen_avsattning(self):
        p = self.preview(self.book(tax=700, tax_label="Kvarskatt"))
        self.assertEqual([f["ref"] for f in self.flags(p, "layout")], ["C23"])
        self.stopped(p, "Kvarskatt")
        outside = next(f for f in self.flags(p, "outside_sum") if f["ref"] == "C23")
        self.commit(p, {self.flags(p, "layout")[0]["id"]: "accept", outside["id"]: "bill"})
        self.assertEqual(self.items(kind="reserve_alloc"), [])
        self.assertEqual([(i["label"], i["budget"]) for i in self.items(kind="bill")], [("Kvarskatt", kr(700))])

    @staticmethod
    def label(flag, value):
        return next(o["label"] for o in flag["options"] if o["value"] == value)


class ChoiceTest(ReserveBase):
    def test_varje_konto_ar_ett_eget_val(self):
        trip = self.account("Resa")
        twin = self.account("Resa")
        p, flag = self.review("Bilservice")
        labels = [o["label"] for o in flag["options"]]
        self.assertEqual(len(labels), len(set(labels)))
        for text in (f"Betalning ur Resa (nr {trip})", f"Betalning ur Resa (nr {twin})", "Betalning ur Transportreserv",
                     "Fordonsskatt ur Fordonsskatt & linser", "Linser ur Fordonsskatt & linser"):
            self.assertIn(text, labels)
        for text, account, ptype in ((f"nr {twin}", twin, None), ("Linser ur", self.tax, "lenses"),
                                     ("Fordonsskatt ur", self.tax, "tax")):
            batch, _ = self.commit(p, {flag["id"]: self.option(flag, text)})
            self.assertEqual(self.payments(), [("Bilservice", kr(900), account, ptype)])
            self.undo(batch)

    def test_kontots_namn_i_etiketten(self):
        trip, far = self.account("Resa"), self.account("Resa USA")
        for label, account in (("Biljett ur Resa", trip), ("Biljett ur Resa USA", far), ("Biljett, reserv Resa", trip)):
            p, flag = self.review(label)
            self.assertEqual(flag["default"], "reserve_payment", label)
            batch, _ = self.commit(p)
            self.assertEqual(self.payments(), [(label, kr(900), account, None)])
            self.undo(batch)
        self.assertEqual(self.review("Resa till Lund")[1]["default"], "bill")
        self.account("Bil")
        p, _ = self.review("Bil ur transportreserv")
        self.commit(p)
        self.assertEqual(self.payments()[0][2], self.transport)

    def test_flera_transportreserver_kraver_val(self):
        second = self.account("Mc-reserv", purpose="transport")
        p, _ = self.review("Bilservice ur transportreserv")
        flag, = self.flags(p, "account_link")
        self.assertEqual(flag["default"], STOP)
        self.stopped(p, "flera reserver")
        self.commit(p, {flag["id"]: f"account:{second}"})
        self.assertEqual(self.payments()[0][2], second)

    def test_flera_skattereserver_i_aldre_mall_ger_en_fraga(self):
        second = self.account("Skatt två", purpose="tax")
        p = self.preview(self.book(("Fordonsskatt", 1500), ("Linser", 600), 0, 500))
        flag, = self.flags(p, "account_link")
        self.stopped(p, "flera reserver")
        self.commit(p, {flag["id"]: f"account:{second}"})
        self.assertEqual([x[2:] for x in self.payments()], [(second, "tax"), (second, "lenses")])
        self.assertEqual({i["account_id"]: i["budget"] for i in self.items(kind="reserve_alloc")},
                         {self.transport: 0, second: kr(500)})

    def test_valet_rakning_lamnar_ingen_reservkoppling(self):
        p, flag = self.review("Fordonsskatt")
        self.commit(p, {flag["id"]: "bill"})
        self.assertEqual([(i["kind"], i["account_id"], i["payment_class"]) for i in self.items() if i["label"] == "Fordonsskatt"],
                         [("bill", None, None)])
        p = self.preview(self.book(h15=("Fordonsskatt", 900)), 2026)  # inte skatteraden i mallen
        self.assertEqual(self.flags(p, "review")[0]["default"], "bill")
        self.commit(p)
        self.assertEqual([i["account_id"] for i in self.items(2026)], [None, None])

    def test_konto_som_andras_efter_granskningen_stoppar(self):
        trip = self.account("Resa")
        p, flag = self.review("Bilservice")
        choice = {flag["id"]: self.option(flag, "ur Resa")}
        for name, archived in (("Semester", 0), ("Resa", 1)):
            self.conn.execute("UPDATE accounts SET name=?, archived=? WHERE id=?", (name, archived, trip))
            self.stopped(p, "Läs in filen igen", choice)

    def test_ersatt_visar_ratt_kopplingar(self):
        trip = self.account("Resa")
        self.add("reserve_payment", "Biljett", kr(900), account_id=trip)
        p, _ = self.review("Biljett ur Resa")
        self.assertFalse(self.flags(p, "replace_links"))
        self.commit(p, strategy="replace")
        self.assertEqual(self.payments(), [("Biljett ur Resa", kr(900), trip, None)])


class RoundTripTest(ReserveBase):
    def fill(self):
        self.second = self.account("Skatt två", purpose="tax")
        self.add("net_salary", "Lön", kr(30000))
        self.add("reserve_alloc", "Transport", kr(2000), account_id=self.transport)
        for account, amount in ((self.tax, 500), (self.second, 200)):
            self.add("reserve_alloc", "Skatt", kr(amount), account_id=account)
        self.add("reserve_payment", "Fordonsskatt", kr(1500), account_id=self.tax, payment_class="tax")
        self.add("reserve_payment", "Linser", kr(600), account_id=self.tax, payment_class="lenses")
        self.add("reserve_payment", "Bilservice", kr(900), account_id=self.transport)

    def test_eget_syfte_vid_nytt_konto_och_sammanfogning(self):
        aid = self.account("Fritid", purpose="other:Cykelservice")
        self.add("reserve_alloc", "Cykel", kr(39), account_id=aid)
        self.add("reserve_payment", "Slang", kr(18), account_id=aid)
        data = self.export()
        self.commit(self.preview(data), strategy="merge")
        self.assertEqual(len([r for r in self.items() if r["account_id"] == aid]), 2)
        self.conn.execute("DELETE FROM items WHERE account_id=?", (aid,))
        self.conn.execute("DELETE FROM accounts WHERE id=?", (aid,))
        self.commit(self.preview(data, 2030))
        row = self.conn.execute("SELECT id, purpose FROM accounts WHERE name='Fritid'").fetchone()
        self.assertEqual(row["purpose"], "other:Cykelservice")
        self.assertEqual(len([r for r in self.items(2030) if r["account_id"] == row["id"]]), 2)

    def test_nytt_ar_och_ersatt_behaller_konton(self):
        self.fill()
        want = sorted((i["kind"], i["budget"], i["account_id"], i["payment_class"]) for i in self.items())
        data, state = self.export(), self.state()
        p = self.preview(data, 2030)
        self.assertFalse(self.flags(p, "account_link", "outside_sum"))
        self.assertFalse([u for u in p["unmapped"] if u["ref"].startswith(("AP", "AQ", "AR"))])
        self.commit(p)
        self.assertEqual(sorted((i["kind"], i["budget"], i["account_id"], i["payment_class"])
                                for i in self.items(2030)), want)
        self.conn.execute("DELETE FROM months WHERE year=2030")
        p = self.preview(data)
        self.assertFalse(self.flags(p, "replace_links"))
        batch, _ = self.commit(p, strategy="replace")
        self.undo(batch)
        self.assertEqual(self.state()["items"], state["items"])

    def test_sammanfoga_egen_export_andrar_inget(self):
        self.fill()
        before = self.state()
        p = self.preview(self.export())
        self.assertEqual({r["status"] for r in p["merge_plan"][0]["rows"]}, {"same"})
        self.commit(p, strategy="merge")
        self.assertEqual(self.state()["items"], before["items"])

    def test_flera_betalningar_i_h14_dubbleras_inte(self):
        for label, amount in (("Fordonsskatt bil", 1000), ("Fordonsskatt släp", 500)):
            self.add("reserve_payment", label, kr(amount), account_id=self.tax, payment_class="tax")
        self.assertEqual(self.sheet()["H14"].value, 1500)
        p = self.preview(self.export())
        flag, = self.flags(p, "merge_conflict")
        self.assertIn("kan ingå", flag["text"])
        self.stopped(p, "kan ingå", strategy="merge")
        self.commit(p, {flag["id"]: "skip"}, "merge")
        self.assertEqual(len(self.payments()), 2)

    def test_obesvarad_rad_som_redan_finns_stoppar_inte_sammanfogning(self):
        self.add("reserve_payment", "Bilservice ur reserv", kr(900), account_id=self.transport)
        p, _ = self.review("Bilservice ur reserv")
        self.commit(p, strategy="merge")
        self.assertEqual(len(self.payments()), 1)

    def test_aldre_export_blir_inte_betald(self):
        self.add("reserve_payment", "Fordonsskatt", kr(1500), account_id=self.tax, payment_class="tax")

        def older(wb):
            wb["1"]["G14"] = "Fordonsskatt (betald ur reserv)"
            wb["1"].delete_cols(openpyxl.utils.column_index_from_string("AP"), 3)
        data = self.export(edit=older)
        self.assertEqual({r["status"] for r in self.preview(data)["merge_plan"][0]["rows"]}, {"same"})
        self.commit(self.preview(data, 2030))
        self.assertEqual(self.payments(2030), [("Fordonsskatt", kr(1500), self.tax, "tax")])

    def test_omdopt_huvudreserv_och_annan_databas(self):
        self.add("reserve_alloc", "Skatt", kr(500), account_id=self.tax)
        data = self.export()
        self.conn.execute("UPDATE accounts SET name='Bilens skatt' WHERE id=?", (self.tax,))
        flag, = self.flags(self.preview(data, 2030), "account_link")
        self.assertEqual(flag["default"], STOP)
        self.assertIn("Bilens skatt", flag["text"])

        def foreign(wb):
            wb["1"]["AQ3"], wb["1"]["AR3"] = "Okänt konto", "K999"
        p = self.preview(self.export(edit=foreign), 2030)
        flag, = self.flags(p, "account_link")
        self.assertEqual(flag["default"], f"account:{self.tax}")
        count = self.conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        self.commit(p)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], count)

    def test_oklar_post_pa_skattekontot_behaller_namnet(self):
        self.add("reserve_payment", "Bilservice", kr(900), account_id=self.tax)
        ws = self.sheet()
        self.assertEqual((ws["H14"].value, ws["W2"].value, ws["Y2"].value), (None, "Bilservice", RESERVE_TYPES["tax"]))
        self.commit(self.preview(self.export(), 2030))
        self.assertEqual(self.payments(2030), [("Bilservice", kr(900), self.tax, None)])


class ExportTest(ReserveBase):
    def test_obetald_skatt_heter_aldrig_betald(self):
        # Äldre importer kan ha sparat den gamla rubriken som postens namn.
        old = "Fordonsskatt (betald ur reserv)"
        self.add("reserve_payment", old, kr(1500), account_id=self.tax, payment_class="tax")
        other = self.account("Skatt två", purpose="tax")
        self.add("reserve_payment", old, kr(700), account_id=other, payment_class="tax")
        self.add("bill", old, kr(300))
        wb = openpyxl.load_workbook(io.BytesIO(self.export()))
        self.assertEqual(wb["1"]["H14"].value, 1500)
        texts = [str(c.value).lower() for m in range(1, 13) for row in wb[str(m)].iter_rows() for c in row if c.value]
        self.assertFalse([t for t in texts if "betald" in t])

    def names(self, year):
        ws = self.sheet(year, "Spar1")
        return {ws.cell(r, 2).value: ws.cell(r, 4).value for r in range(2, ws.max_row + 1) if ws.cell(r, 2).value}

    def test_framtida_konton_visas_inte_i_tidigare_ars_spar1(self):
        self.account("Från start", "savings", opening=kr(100), opening_year=2024, opening_month=1)
        self.account("Framtida", "savings", opening=kr(900), opening_year=2026, opening_month=3)
        later = self.account("Senare utan start", "savings")
        self.add("savings_transfer", "Spar", kr(50), year=2026, account_id=later)
        checked = self.account("Avstämd senare")
        self.conn.execute("INSERT INTO reserve_checks VALUES(?,2026,2,?)", (checked, kr(400)))
        self.add("reserve_payment", "Bilservice", kr(80), year=2026, account_id=self.transport)
        self.assertEqual(self.names(2025), {"Från start": 100, "Fordonsskatt & linser": "okänt"})
        self.assertEqual(self.names(2026), {"Från start": 100, "Framtida": 900, "Senare utan start": "okänt",
                                            "Avstämd senare": 400, "Fordonsskatt & linser": "okänt",
                                            "Transportreserv": "okänt"})


class ApiTest(ServerMixin, ReserveBase):
    def test_val_via_api(self):
        self.c.setup()
        trip = self.account("Resa")
        raw = save_with_cache(self.book(("Biljett ur reserv", 900)))
        code, p, _ = self.c.req("POST", "/api/import/preview?year=2025", raw=raw)
        self.assertEqual(code, 200, p)
        choices = {f["id"]: f["default"] for f in p["flags"] if f["options"]}
        self.assertEqual(self.c.req("POST", "/api/import/commit", {"token": p["token"], "decisions": choices})[0], 400)
        flag, = self.flags(p, "review")
        choices[flag["id"]] = self.option(flag, "ur Resa")
        body = {"token": p["token"], "decisions": choices}
        code, answer, _ = self.c.req("POST", "/api/import/compare", body)
        self.assertEqual((code, answer["months"][0]["proposal"]["bills_total"]), (200, 0), answer)
        self.assertEqual(self.c.req("POST", "/api/import/commit", body)[0], 200)
        self.assertEqual(self.payments(), [("Biljett ur reserv", kr(900), trip, None)])


if __name__ == "__main__":
    unittest.main()
