"""Kodgranskningens Excel-fynd 4–8, 14–18, 23, 24 och 26. Alla namn och belopp är påhittade."""
import io
import json
import unittest

import openpyxl

from app import calc, db, planning, xlsx_export, xlsx_import
from app.xlsx_util import META_COLUMNS, save_with_cache
from tests.helpers import ServerMixin, kr
from tests.test_excel_review import COL, STOP, Base


def plain(text):
    return text.replace("\xa0", " ")


class Base041(Base):
    def setUp(self):
        super().setUp()
        self.tax, self.transport = (db.reserve_id(self.conn, p) for p in ("tax", "transport"))

    def choices(self, p, **types):
        """Förval för alla frågor, som i gränssnittet, och valt svar per frågetyp."""
        return {f["id"]: types.get(f["type"], f["default"]) for f in p["flags"] if f["options"]}

    def month(self, month=1, year=2025):
        return dict(self.conn.execute("SELECT * FROM months WHERE year=? AND month=?", (year, month)).fetchone())

    def set_month(self, month=1, year=2025, **values):
        mid = db.get_or_create_month(self.conn, year, month)[0]
        for key, value in values.items():
            self.conn.execute(f"UPDATE months SET {key}=? WHERE id=?", (value, mid))
        return mid

    def status(self, month=1, value=None, year=2025):
        key = f"month-status-{self.month(month, year)['id']}"
        if value:
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, value))
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row and row[0]

    def rows(self, year=2025, month=1):
        keys = ("kind", "label", "budget", "method", "recurring", "account_id", "debt_id", "amort", "interest", "pay_day",
                "note", "marker", "payment_class")
        return sorted((tuple(i[k] for k in keys) for i in self.items(year, month)), key=repr)

    def planned(self, p, decisions=None, month=1):
        chosen = {**{f["id"]: f["default"] for f in p["flags"]}, **(decisions or {})}
        xlsx_import._attach_comparison(p, chosen)
        return next(m for m in p["months"] if m["month"] == month)["proposal"]["planned"]

    @staticmethod
    def without_parts(wb):
        """Som exporter före 0.4.1: inga delposter och inga uppgifter om återkommande."""
        for name in map(str, range(1, 13)):
            wb[name].delete_cols(openpyxl.utils.column_index_from_string(COL["year"]), 30)
        wb["ÄNDRA!!"]["A1"] = None

    def notes(self, data):
        ws = openpyxl.load_workbook(io.BytesIO(data))["ÄNDRA!!"]
        return [str(c.value) for row in ws.iter_rows() for c in row if c.value]


class MergedRows(Base041):
    """Punkt 4 och 17."""
    def autogiro(self):
        for n in range(13):
            self.add("autogiro", f"Tjänst {n}", kr(100 + n), method="autogiro")

    def bills(self):
        return calc.month_summary(self.conn, 2025, 1)[2]["bills_total"]

    def test_unchanged_file_adds_nothing(self):
        self.autogiro()
        data = self.export()
        ws = openpyxl.load_workbook(io.BytesIO(data), data_only=True)["1"]
        self.assertEqual((ws["N30"].value, ws["O30"].value, ws["O31"].value), ("Övrigt (3 poster)", 333, 1378))
        for edit in (None, self.without_parts):
            with self.subTest(older=bool(edit)):
                before = self.rows()
                p = self.preview(self.export(edit=edit))
                self.assertEqual({r["status"] for r in p["merge_plan"][0]["rows"]}, {"same"})
                self.assertEqual(self.commit(p, self.choices(p), "merge")[1]["items"], 0)
                self.assertEqual((self.rows(), self.bills()), (before, kr(1378)))

    def test_older_bundle_that_does_not_match_needs_review(self):
        self.autogiro()
        data = self.export(edit=self.without_parts)
        self.conn.execute("UPDATE items SET budget=? WHERE label='Tjänst 12'", (kr(150),))
        p = self.preview(data)
        flag, = self.flags(p, "merge_conflict")
        self.assertEqual((flag["ref"], flag["default"]), ("O30", STOP))
        self.stopped(p, "summa av flera poster", self.choices(p), "merge")
        self.assertEqual(self.commit(p, self.choices(p, merge_conflict="skip"), "merge")[1]["items"], 0)

    def test_new_parts_do_not_duplicate_an_older_bundle(self):
        self.autogiro()
        data = self.export()
        self.conn.execute("DELETE FROM items WHERE label IN ('Tjänst 10','Tjänst 11','Tjänst 12')")
        self.add("autogiro", "Övrigt (3 poster)", kr(333))
        p = self.preview(data)
        self.assertEqual(len(self.flags(p, "merge_conflict")), 3)
        self.stopped(p, "samlingsposten", self.choices(p), "merge")

    def test_only_missing_part_is_added(self):
        self.autogiro()
        data = self.export()
        self.conn.execute("DELETE FROM items WHERE label='Tjänst 11'")
        p = self.preview(data)
        self.assertEqual(self.commit(p, self.choices(p), "merge")[1]["items"], 1)
        self.assertEqual(self.bills(), kr(1378))

    def test_loans_savings_and_other_details_survive(self):
        fund = self.account("Fond", "savings")
        car = self.debt("Billån", kr(20000))
        for n in range(27):
            self.add("bill", f"Räkning {n}", kr(10 + n), method="e-faktura")
        self.add("debt_payment", "Billån", kr(1000), debt_id=car, amort=kr(800), interest=kr(200), method="manuell")
        self.add("bill", "Engång", kr(77), recurring=0, note="Bara i år", marker="!", method="kort")
        self.add("bill", "Kreditköp", kr(55), method="kreditkort")
        for n in range(12):
            self.add("savings_transfer", f"Spar {n}", kr(20 + n), account_id=fund, method="autogiro")
        for n in range(12):
            self.add("benefit" if n % 2 else "other_income", f"{'Bidrag' if n % 2 else 'Inkomst'} {n}", kr(500 + n), pay_day=n + 1, note=f"Not {n}")
        for n in range(31):  # samlingsrad på rad 30, samma rad som autogiro
            self.add("card_sub", f"Abonnemang {n}", kr(5 + n), method="kort")
        data = self.export()
        p = self.preview(data, 2030)
        self.assertFalse(self.flags(p, "merged_row", "merged_old", "loan_split", "loan_link", "account_link", "outside_sum"))
        self.assertFalse([u for u in p["unmapped"] if openpyxl.utils.cell.coordinate_to_tuple(u["ref"])[1] > 44])
        self.commit(p, self.choices(p, year_mismatch="accept"))
        self.assertEqual(self.rows(2030), self.rows())
        # Samma fil igen till samma år ska inte lägga till något.
        p = self.preview(data)
        self.assertEqual(self.commit(p, self.choices(p), "merge")[1]["items"], 0)
        note = next(t for t in self.notes(data) if "fasta räkningar" in t)
        self.assertIn("1 lånebetalning", note)

    def test_old_bundle_warns_about_lost_loan(self):
        car = self.debt("Billån", kr(20000))
        for n in range(30):
            self.add("bill", f"Räkning {n}", kr(10 + n), method="manuell")
        self.add("debt_payment", "Billån", kr(1000), debt_id=car, amort=kr(800), interest=kr(200), method="manuell")
        flag, = self.flags(self.preview(self.export(edit=self.without_parts), 2030), "merged_old")
        self.assertIn("ränta och amortering", flag["text"])

    def test_changed_sum_in_excel_must_be_chosen(self):
        self.autogiro()

        def edit(wb):
            wb["1"]["O30"] = 400
        data = self.export(edit=edit)
        for year, answer, total in ((2030, "parts", 1378), (2031, "total", 1445)):
            p = self.preview(data, year)
            self.stopped(p, "delposterna", self.choices(p, year_mismatch="accept"))
            chosen = self.choices(p, year_mismatch="accept", merged_row=answer)
            expected = self.planned(p, chosen)["total"]
            self.assertEqual(self.commit(p, chosen)[1]["items"], expected)
            self.assertEqual(calc.month_summary(self.conn, year, 1)[2]["bills_total"], kr(total))
        # Vid sammanfogning finns alla delposter redan. Den ändrade summan får inte läggas till av sig själv.
        p = self.preview(data)
        self.assertEqual(self.commit(p, self.choices(p), "merge")[1]["items"], 0)
        self.stopped(p, "summa av flera poster", self.choices(p, merged_row="total"), "merge")

    def test_moved_rows_keep_parts(self):
        from tests.test_import_fixes import shift
        self.autogiro()
        p = self.preview(self.export(edit=lambda wb: shift(wb["1"], 1)), 2030)
        self.commit(p, self.choices(p, year_mismatch="accept"))
        self.assertEqual(self.rows(2030), self.rows())


class Recurring(Base041):
    """Punkt 5."""
    def fill(self):
        trip = self.account("Resa")
        for kind, label, kw in (("bill", "Fast", {}), ("card_sub", "Tidning", {}), ("autogiro", "Larm", {}),
                                ("benefit", "Bidrag", {}), ("reserve_alloc", "Resa", {"account_id": trip}),
                                ("reserve_payment", "Biljett", {"account_id": trip}), ("card_invoice", "Faktura", {})):
            for flag in (0, 1):
                self.add(kind, f"{label} {flag}", kr(100 + flag), recurring=flag, **kw)
        self.add("reserve_alloc", "Transport", kr(300), account_id=self.transport, recurring=0)
        self.add("reserve_payment", "Fordonsskatt", kr(400), account_id=self.tax, payment_class="tax", recurring=1)

    def test_choice_survives_and_next_month_is_the_same(self):
        self.fill()
        p = self.preview(self.export(), 2030)
        self.assertFalse(p["warnings"])
        self.commit(p, self.choices(p, year_mismatch="accept"))
        self.assertEqual({(i["label"], i["recurring"]) for i in self.items(2030)},
                         {(i["label"], i["recurring"]) for i in self.items()})
        copied = [sorted(r["label"] for r in planning.preview(self.conn, (y, 1), (y, 2), "recurring")["rows"]) for y in (2025, 2030)]
        self.assertEqual(copied[0], copied[1])
        self.assertIn("Faktura 1", copied[1])
        self.assertNotIn("Fast 0", copied[1])

    def test_unknown_gives_a_warning(self):
        self.fill()
        p = self.preview(self.export(edit=self.without_parts), 2030)
        self.assertTrue(any("inte vilka poster som är återkommande" in w for w in p["warnings"]))
        self.assertTrue(any("återkommande" in w for w in self.preview(self.loans(), 2031)["warnings"]))

        def new_row(wb):
            wb["1"]["G9"], wb["1"]["H9"] = "Ny rad", 50
        warning, = self.preview(self.export(edit=new_row), 2030)["warnings"]
        self.assertIn("1!H9", warning)

    def test_mixed_sum_must_be_chosen(self):
        for flag, amount in ((1, 500), (0, 130)):
            self.add("reserve_alloc", "Skatt", kr(amount), account_id=self.tax, recurring=flag)
        p = self.preview(self.export(), 2030)
        flag, = self.flags(p, "recurring_mixed")
        self.assertEqual(flag["ref"], "C23")
        self.stopped(p, "engångsposter", self.choices(p, year_mismatch="accept"))
        self.commit(p, self.choices(p, year_mismatch="accept", recurring_mixed="0"))
        self.assertEqual([(i["budget"], i["recurring"]) for i in self.items(2030)], [(kr(630), 0)])
        p = self.preview(self.export())  # finns redan och behöver inget svar
        self.assertEqual(self.planned(p)["open_merge"], [])
        self.commit(p, self.choices(p), "merge")


class Replace(Base041):
    """Punkt 6."""
    def fill(self):
        self.set_month(gross=kr(40000), living_budget=kr(9000))
        self.rent = self.add("bill", "Hyra", kr(8000), actual=kr(8100), paid=1, note="Höjd från mars", method="e-faktura")
        self.add("bill", "Egen post", kr(300))
        self.add("net_salary", "Lön", kr(30000))

    def test_every_loss_is_listed_before_confirmation(self):
        self.fill()
        self.status(value="done")
        before = list(self.conn.iterdump())
        p = self.preview(self.loans(G2="Hyra", H2=8000, G3="Ny", H3=50, C2=41000))
        diff = self.planned(p)["replace"]
        self.assertEqual(list(self.conn.iterdump()), before, "förhandsvisningen får inte skriva")
        self.assertEqual([r["label"] for r in diff["removed"]], ["Egen post"])
        self.assertEqual([r["label"] for r in diff["added"]], ["Ny"])
        changed, = diff["changed"]
        text = plain("; ".join(changed["details"]))
        self.assertEqual(changed["label"], "Hyra")
        for part in ("Utfall 8 100,00 kr försvinner", "Betalmarkeringen försvinner", "Höjd från mars", "e-faktura"):
            self.assertIn(part, text)
        month = plain("; ".join(diff["month"]))
        for part in ("Bruttolön 40 000,00 kr blir 41 000,00 kr", "Levnadsbudget 9 000,00 kr blir 0,00 kr", "Klar"):
            self.assertIn(part, month)
        flag, = self.flags(p, "replace_loss")
        self.stopped(p, "1 post försvinner och 1 ändras", self.choices(p), "replace")
        self.commit(p, self.choices(p))  # Hoppa över påverkas inte
        batch, _ = self.commit(self.preview(self.loans(G2="Hyra", H2=8000)), {flag["id"]: "accept"}, "replace")
        self.assertEqual({i["label"] for i in self.items()}, {"Lön", "Hyra"})
        self.undo(batch)
        self.assertEqual(self.items()[0]["actual"], kr(8100))

    def test_other_choices_change_the_list(self):
        self.fill()
        p = self.preview(self.loans(G2="Hyra", H2=8000, G14="Veterinär", H14=200))
        flag, = self.flags(p, "review")
        self.assertIn("Veterinär", [r["label"] for r in self.planned(p)["replace"]["added"]])
        self.assertNotIn("Veterinär", [r["label"] for r in self.planned(p, {flag["id"]: "ignore"})["replace"]["added"]])

    def test_unchanged_export_loses_nothing(self):
        fund, car = self.account("Fond", "savings"), self.debt("Billån", kr(5000))
        self.set_month(gross=kr(40000), living_budget=kr(9000))
        self.add("net_salary", "Lön", kr(30000), pay_day=25)
        self.add("savings_transfer", "Spar", kr(500), account_id=fund, method="autogiro")
        self.add("debt_payment", "Billån", kr(300), debt_id=car, amort=kr(200), interest=kr(100))
        self.add("reserve_alloc", "Transport", kr(700), account_id=self.transport, recurring=0)
        p = self.preview(self.export())
        self.assertEqual(self.planned(p)["replace"]["losses"], 0, self.planned(p)["replace"])
        self.assertFalse(self.flags(p, "replace_links"))
        self.assertEqual(self.flags(p, "replace_loss")[0]["default"], STOP)
        rows = self.rows()
        self.commit(p, self.choices(p), "replace")
        self.assertEqual(self.rows(), rows)

    def test_balance_change_is_listed(self):
        self.debt("Banklån", kr(90000))
        self.add("bill", "Hyra", kr(100))
        diff = self.planned(self.preview(self.loans(("Banklån", 80000))))["replace"]
        self.assertIn("Skuldsaldo Banklån 90 000,00 kr blir 80 000,00 kr", plain("; ".join(diff["month"])))


class Unknown(Base041):
    """Punkt 8 och 24."""
    LIVING = {"B20": "Levnadsbudget", "C20": "=ROUND(9000.4,0)"}

    def book(self, **cells):
        out = io.BytesIO()
        self.loans(**cells).save(out)  # utan sparade formelresultat
        return out.getvalue()

    def test_unknown_living_budget_stops(self):
        p = self.preview(self.book(**self.LIVING))
        flag, = self.flags(p, "unknown_value")
        self.assertEqual((flag["ref"], flag["default"]), ("C20", STOP))
        self.stopped(p, "levnadsbudget är okänd")
        self.assertEqual(self.planned(p)["open"], [flag["id"]])
        m = p["months"][0]
        self.assertIsNone(m["proposal"]["extra"])
        self.assertEqual(m["proposal"]["disposable"], kr(30000))
        self.planned(p, {flag["id"]: "zero"})
        self.assertEqual(m["proposal"]["extra"], kr(30000))
        self.commit(p, {flag["id"]: "zero"})
        self.assertEqual(self.month()["living_budget"], 0)

    def test_text_and_error_values_are_unknown_too(self):
        for value in ("vet ej", "#NAME?"):
            flag, = self.flags(self.preview(self.book(B20="Levnadsbudget", C20=value)), "unknown_value")
            self.assertEqual(flag["default"], STOP)
        self.assertFalse(self.flags(self.preview(self.book(B20="Levnadsbudget", C20=0)), "unknown_value"))
        self.assertFalse(self.flags(self.preview(self.book(B20="Levnadsbudget", C20="=9000+1")), "unknown_value"))

    def test_only_the_month_is_held_back(self):
        out = io.BytesIO()
        self.loans(sheets=("1", "2"), **self.LIVING).save(out)
        p = self.preview(out.getvalue())
        flag, = self.flags(p, "unknown_value")
        self.assertEqual(self.planned(p, {flag["id"]: "skip"})["total"], 0)
        summary = self.commit(p, {flag["id"]: "skip"})[1]
        self.assertEqual((summary["months_skipped"], summary["months_created"]), ([1], 1))
        self.assertIsNone(calc.load_month(self.conn, 2025, 1)[0])

    def test_existing_value_can_be_kept(self):
        self.add("net_salary", "Lön", kr(30000))
        self.set_month(living_budget=kr(8000))
        p = self.preview(self.book(**self.LIVING))
        self.commit(p, self.choices(p), "merge")  # sammanfogning rör inte appens belopp
        flag, = self.flags(p, "unknown_value")
        self.stopped(p, "okänd", {flag["id"]: STOP}, "replace")
        self.commit(p, {flag["id"]: "keep"}, "replace")
        self.assertEqual(self.month()["living_budget"], kr(8000))

    def test_unknown_row_is_not_zero(self):
        p = self.preview(self.book(G2="El", H2="=ROUND(1.5,0)"))
        flag, = self.flags(p, "unknown_value")
        self.stopped(p, "'El' är okänt")
        self.assertIsNone(p["months"][0]["proposal"]["bills_total"])
        self.commit(p, {flag["id"]: "ignore"})
        self.assertEqual([i["label"] for i in self.items()], ["Lön"])
        p = self.preview(self.book(G14="Fordonsskatt", H14="=ROUND(1.5,0)"), 2026)
        self.stopped(p, "Fordonsskatt")

    def test_empty_savings_row_follows_the_choice(self):
        for year, answer in ((2025, "autogiro"), (2026, "savings_transfer")):
            p = self.preview(self.loans(N20="Fondspar"), year)
            self.assertEqual({f["type"] for f in p["flags"] if f["ref"] == "O20"}, {"autogiro_savings", "empty_value"})
            self.commit(p, self.choices(p, autogiro_savings=answer))
            self.assertEqual([(i["label"], i["budget"]) for i in self.items(year, kind=answer)], [("Fondspar", 0)])
        p = self.preview(self.loans(N20="Fondspar"), 2027)
        self.commit(p, self.choices(p, empty_value="ignore"))
        self.assertEqual([i["label"] for i in self.items(2027)], ["Lön"])


class Sheets(Base041):
    """Punkt 14 och 23."""
    def test_values_are_kept_and_differences_listed(self):
        wb = self.loans()
        a, b, c = wb.create_sheet("Underhållstöd"), wb.create_sheet("Eget blad"), wb.create_sheet("Spar1")
        a["A1"], a["A2"], a["A3"], a["A4"] = 1500, 250.5, "=SUM(A1:A2)", "=ROUND(A1,0)"
        a["A5"] = "='[1]Annan fil'!A1"
        b["A1"], c["B2"] = "Text", "Buffert"
        saved = save_with_cache(wb)
        raw = io.BytesIO()
        wb.save(raw)
        for year, data in ((2025, saved), (2026, raw.getvalue())):  # med och utan sparat resultat
            self.commit(self.preview(data, year))
            out = self.export(year)
            ws = openpyxl.load_workbook(io.BytesIO(out))["Underhållstöd"]
            self.assertEqual((ws["A3"].value, ws["A4"].data_type, ws["A5"].data_type), (1750.5, "s", "s"))
            notes = "\n".join(self.notes(out))
            for text in ("'Eget blad' (1 celler)", "A3 (SUM(A1:A2) = 1750.5)", "Spar1", "A4 (ROUND(A1,0))"):
                self.assertIn(text, notes)
        self.assertEqual(xlsx_export.build_with_warnings(self.conn, 2025)[1], [])

    def test_notes_and_year_are_not_repeated(self):
        self.add("bill", "Hyra", kr(5000))
        for year in (2025, 2026, 2027):
            data = self.export(year)
            texts = self.notes(data)
            self.assertEqual(sum(t.startswith(xlsx_import.EXPORT_HEAD) for t in texts), 1)
            self.assertIn(f"år {year}.", texts[0])
            self.assertEqual(len(texts), len(set(texts)))
            p = self.preview(data, year + 1)
            self.assertEqual(p["file_year"], year)
            self.commit(p, self.choices(p, year_mismatch="accept"))

    def test_other_year_must_be_confirmed(self):
        self.add("bill", "Hyra", kr(5000))
        data = self.export()
        self.assertFalse(self.flags(self.preview(data), "year_mismatch"))
        p = self.preview(data, 2027)
        flag, = self.flags(p, "year_mismatch")
        self.assertEqual((flag["id"], p["file_year"]), (xlsx_import.YEAR_FLAG, 2025))
        self.stopped(p, "export för 2025", self.choices(p))
        self.assertEqual(self.commit(p, self.choices(p, year_mismatch="accept"))[1]["file_year"], 2025)
        # Äldre export har bara rubriken och ett vanligt blad saknar uppgift.
        def older(wb):
            wb["1"].delete_cols(openpyxl.utils.column_index_from_string(COL["year"]), 30)
        self.assertEqual(self.preview(self.export(edit=older), 2028)["file_year"], 2025)
        self.assertIsNone(self.preview(self.loans(), 2028)["file_year"])


class MergeFields(Base041):
    """Punkt 16."""
    def test_zero_must_be_chosen_and_difference_is_shown(self):
        self.add("net_salary", "Lön", kr(30000))
        wb = dict(B2="Brutto", C2=40000, B20="Levnadsbudget", C20=9000)
        self.set_month(living_budget=kr(7000))
        p = self.preview(self.loans(**wb))
        gross, living = self.flags(p, "merge_field")
        self.assertEqual((gross["default"], living["default"]), (STOP, "keep"))
        self.assertIn("7 000,00 kr i KronSynq och 9 000,00 kr i filen", plain(living["text"]))
        self.stopped(p, "bruttolön", self.choices(p), "merge")
        self.assertEqual(self.planned(p)["open"], [], "frågan gäller bara Sammanfoga")
        before = self.state()
        batch, _ = self.commit(p, {gross["id"]: "file", living["id"]: "file"}, "merge")
        self.assertEqual((self.month()["gross"], self.month()["living_budget"]), (kr(40000), kr(9000)))
        self.undo(batch)
        self.assertEqual(self.state(), before)
        summary = self.commit(self.preview(self.loans(**wb)), {gross["id"]: "keep"}, "merge")[1]
        self.assertEqual((self.month()["gross"], self.month()["living_budget"]), (0, kr(7000)))
        self.assertEqual({x["ref"] for x in summary["skipped_items"]} & {"C2", "C20"}, {"C2", "C20"})


class Undo(Base041):
    """Punkt 15 och 18."""
    def book(self):
        return self.loans(B2="Brutto", C2=40000, B20="Levnadsbudget", C20=9000, G2="Hyra", H2=8000)

    def report(self, batch):
        return json.loads(self.conn.execute("SELECT summary FROM import_batches WHERE id=?", (batch,)).fetchone()[0])["undo"]

    def test_imported_fields_are_removed_and_the_rest_is_reported(self):
        batch, _ = self.commit(self.preview(self.book()))
        self.add("bill", "Egen", kr(50))
        self.conn.execute("UPDATE items SET paid=1 WHERE label='Hyra'")
        self.undo(batch)
        self.assertEqual((self.month()["gross"], self.month()["living_budget"]), (0, 0))
        got = self.report(batch)
        self.assertEqual({(x["label"], x["own"]) for x in got["kept"]}, {("Hyra", False), ("Egen", True)})
        self.assertEqual(got["cleared"], [{"month": 1, "gross": kr(40000), "living": kr(9000)}])

    def test_users_change_of_a_field_is_never_overwritten(self):
        batch, _ = self.commit(self.preview(self.book()))
        self.set_month(gross=kr(41000))
        with self.assertRaisesRegex(xlsx_import.ImportFailure, "ändrats efter importen"):
            self.undo(batch)
        self.assertEqual(self.month()["gross"], kr(41000))

    def test_done_is_restored_after_replace_and_merge(self):
        self.add("bill", "Hyra", kr(7000))
        for strategy in ("replace", "merge"):
            self.status(value="done")
            before = self.state()
            p = self.preview(self.book())
            batch, _ = self.commit(p, {f["id"]: {"merge_field": "file"}.get(f["type"], "accept")
                                       for f in self.flags(p, "merge_field", "replace_loss")}, strategy)
            self.assertIsNone(self.status())
            self.undo(batch)
            self.assertEqual((self.status(), self.state()), ("done", before), strategy)

    def test_later_choice_is_kept(self):
        self.add("bill", "Hyra", kr(7000))
        for old, later in (("done", "started"), (None, "done")):
            self.conn.execute("DELETE FROM meta WHERE key LIKE 'month-status-%'")
            if old:
                self.status(value=old)
            batch, _ = self.commit(self.preview(self.book()), strategy="replace")
            self.status(value=later)
            self.undo(batch)
            self.assertEqual(self.status(), later)
            self.assertEqual(self.report(batch)["status"], [{"month": 1, "status": later}])

    def test_done_is_not_restored_when_imported_rows_remain(self):
        self.add("bill", "El", kr(700))
        self.status(value="done")
        batch, _ = self.commit(self.preview(self.book()), strategy="merge")
        self.conn.execute("UPDATE items SET paid=1 WHERE label='Hyra'")
        self.undo(batch)
        self.assertIn("Hyra", [i["label"] for i in self.items()])
        self.assertIsNone(self.status())

    def test_status_changed_after_preview_stops(self):
        self.add("bill", "Hyra", kr(7000))
        p = self.preview(self.book())
        self.status(value="done")
        self.stopped(p, "Status", strategy="replace")
        self.commit(p)  # månaden hoppas över och rörs inte
        self.assertEqual(self.status(), "done")

    def test_older_import_can_still_be_undone(self):
        self.add("bill", "Hyra", kr(7000))
        batch, _ = self.commit(self.preview(self.book()), strategy="replace")
        snap = json.loads(self.conn.execute("SELECT snapshot FROM import_batches").fetchone()[0])
        for key in ("statuses", "status_after", "basis"):
            snap.pop(key)
        self.conn.execute("UPDATE import_batches SET snapshot=?, summary=NULL", (json.dumps(snap),))
        self.undo(batch)
        self.assertEqual([i["budget"] for i in self.items()], [kr(7000)])


class Api(ServerMixin, Base041):
    """Punkt 6, 7, 23 och 26 genom servern."""
    def setUp(self):
        super().setUp()
        self.c.setup()

    def upload(self, data, year=2025):
        code, p, _ = self.c.req("POST", f"/api/import/preview?year={year}", raw=data)
        self.assertEqual(code, 200, p)
        return p

    def send(self, p, strategy=None, **types):
        return self.c.req("POST", "/api/import/commit", {
            "token": p["token"], "decisions": self.choices(p, **types),
            "strategies": {str(m["month"]): strategy for m in p["existing_months"]} if strategy else {}})[:2]

    def test_answers_are_required_and_backup_comes_first(self):
        self.add("bill", "Egen", kr(100), paid=1)
        data = self.export()
        p = self.upload(data, 2027)
        self.assertEqual(self.send(p)[0], 400)
        self.assertEqual(self.send(p, year_mismatch="accept")[0], 200)
        p = self.upload(save_with_cache(self.loans()))
        removed = p["months"][0]["proposal"]["planned"]["replace"]["removed"]
        self.assertEqual([(r["label"], r["details"]) for r in removed], [("Egen", ["Betalmarkeringen"])])
        code, answer = self.send(p, "replace")
        self.assertEqual(code, 400, answer)
        self.assertEqual([i["label"] for i in self.items()], ["Egen"])
        self.assertEqual(self.send(p, "replace", replace_loss="accept")[0], 200)
        names = [b["name"] for b in self.c.req("GET", "/api/backups")[1]["backups"]]
        self.assertTrue(any("foreersattning" in n for n in names), names)

    def test_replace_loss_after_changing_a_decision(self):
        self.add("bill", "Veterinär", kr(200))
        p = self.upload(save_with_cache(self.loans(G14="Veterinär", H14=200)))
        self.assertEqual(p["months"][0]["proposal"]["planned"]["replace"]["losses"], 0)
        self.assertEqual(self.send(p, "replace", review="ignore")[0], 400)
        self.assertEqual(self.items()[0]["label"], "Veterinär")
        self.assertEqual(self.send(p, "replace", review="ignore", replace_loss="accept")[0], 200)

    def test_done_empty_month_requires_explicit_strategy(self):
        self.set_month()
        self.status(value="done")
        p = self.upload(save_with_cache(self.loans()))
        self.assertFalse(p["existing_months"][0]["blank"])
        self.assertEqual(self.send(p)[0], 200)
        self.assertEqual(self.status(), "done")
        self.assertFalse(self.items())

    def test_undo_answer_has_the_report(self):
        code, answer = self.send(self.upload(save_with_cache(self.loans(C2=40000))))
        self.assertEqual(code, 200, answer)
        self.add("bill", "Egen", kr(50))
        code, got, _ = self.c.req("POST", f"/api/imports/{answer['batch']}/undo", {})
        self.assertEqual((code, got["imports"][0]["summary"]["undo"]["kept"][0]["label"]), (200, "Egen"))

    def test_cells_have_server_rounded_ore(self):
        wb = self.loans()
        ws = wb.create_sheet("Blad2")
        for n, value in enumerate((8.165, -8.165, 1.005, 12, True, "text"), 1):
            ws[f"A{n}"] = value
        batch = self.send(self.upload(save_with_cache(wb)))[1]["batch"]
        cells = self.c.req("GET", f"/api/imports/{batch}/sheets/Blad2")[1]["cells"]
        self.assertEqual([c.get("ore") for c in cells], [817, -817, 101, 1200, None, None])

    def test_mapped_reserve_needs_an_account(self):
        body = dict(year=2025, month=1, kind="reserve_alloc", label="Prov", budget=kr(10), note="Manuellt mappad från Blad2!A1")
        self.assertEqual(self.c.req("POST", "/api/items", body)[0], 400)
        self.assertEqual(self.items(), [])
        self.assertEqual(self.c.req("POST", "/api/items", {**body, "account_id": self.transport})[0], 200)
        self.assertEqual(self.items()[0]["account_id"], self.transport)


class Columns(unittest.TestCase):
    def test_technical_columns_are_unique(self):
        columns = [*META_COLUMNS.values(), *xlsx_import.MAIN_COLUMNS.values(), *xlsx_import.METHOD_COLUMNS.values()]
        for n in (0, 1):
            self.assertEqual(len({c[n] for c in columns}), len(columns))


if __name__ == "__main__":
    unittest.main()
