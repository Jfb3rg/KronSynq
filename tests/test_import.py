"""Excel: analys, flaggor, dubblettskydd, trasig fil, ångra, export och återimport."""
import hashlib
import io
import unittest

import openpyxl

from app import calc, db, xlsx_export, xlsx_import
from app.formula import Evaluator
from tests.helpers import TempDataMixin, XLSX, kr


def load():
    with open(XLSX, "rb") as f:
        return f.read()


class ImportTest(TempDataMixin, unittest.TestCase):
    def preview(self, data=None, year=2025, mapping=None):
        return xlsx_import.analyze(data or load(), year, mapping, "fiktiv.xlsx", self.conn)

    def commit(self, p, **kw):
        with db.tx(self.conn):
            return xlsx_import.commit(self.conn, p, **kw)

    def test_fixture_structure(self):
        wb = openpyxl.load_workbook(XLSX)
        self.assertEqual(len(wb.sheetnames), 19)
        for s in ["ÄNDRA!!", "Blad2", "ÅRS Ekonomi", "Spar1", "Underhållstöd", "Unerhåll uträkning avdrag", "Blad1"]:
            self.assertIn(s, wb.sheetnames)

    def test_preview_flags_and_controls(self):
        p = self.preview()
        types = {}
        for f in p["flags"]:
            types.setdefault(f["type"], []).append(f)
        self.assertEqual([f["ref"] for f in types["review"] if f["sheet"] == "3"], ["H14"])
        self.assertEqual(types["review"][0]["default"], "reserve_payment")
        self.assertEqual({f["ref"] for f in types["outside_sum"]}, {"H34", "I8"})
        self.assertEqual({f["ref"] for f in types["year_single_month"]}, {"D14", "C15"})
        self.assertTrue(any(f["sheet"] == "7" and f["ref"] == "C15" for f in types["formula_no_cache"]))
        self.assertTrue(any(f["sheet"] == "8" for f in types["empty_value"]))
        m1 = p["months"][0]
        comp = {c["ref"]: c for c in m1["comparison"]}
        self.assertEqual(comp["C15"]["legacy"], kr(32000))
        self.assertEqual(comp["C21"]["proposal"], kr(14500))
        self.assertEqual(comp["C24"]["proposal"], kr(4500))
        m3 = {c["ref"]: c for c in p["months"][2]["comparison"]}
        self.assertEqual(m3["C21"]["legacy"], kr(13000))     # äldre kalkyl dubbelbelastar
        self.assertEqual(m3["C21"]["proposal"], kr(14500))
        # kontrollceller blir aldrig poster
        labels = [i["label"] for m in p["months"] for i in m["items"]]
        self.assertNotIn("Summa inkomster", labels)
        self.assertNotIn("Totalsumma", labels)
        self.assertEqual(len(p["supplementary"]), 7)
        self.assertEqual(len(p["months"][0]["items"]), 3 + 8 + 5 + 4)
        self.assertEqual({i["marker"] for i in p["months"][0]["items"] if i["marker"]}, {"✓", "*", "!"})

    def test_commit_values_and_no_template_transactions(self):
        b, s = self.commit(self.preview())
        self.assertEqual(s["months_created"], 12)
        _, _, m1 = calc.month_summary(self.conn, 2025, 1)
        self.assertEqual((m1["income_total"], m1["bills_total"], m1["disposable"], m1["extra"]),
                         (kr(32000), kr(15000), kr(14500), kr(4500)))
        _, items3, m3 = calc.month_summary(self.conn, 2025, 3)
        self.assertEqual(m3["disposable"], kr(14500))
        self.assertEqual(m3["reserve_payments"], kr(1500))
        # supplementary sheets sparade som underlag, inte som poster
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM supplementary_sheets").fetchone()[0], 7)
        self.assertEqual(self.conn.execute("SELECT COUNT(DISTINCT month_id) FROM items").fetchone()[0], 12)
        # skuldsaldon
        d = self.conn.execute("SELECT id FROM debts WHERE name='Billån'").fetchone()[0]
        self.assertEqual(calc.debt_ledger(self.conn, d)["balance"], kr(20000 - 800 * 11))
        # skattereserv över året: 12×500 − 1500
        tax = db.reserve_id(self.conn, "tax")
        self.assertEqual(calc.account_ledger(self.conn, tax)["movement"], kr(4500))
        self.assertTrue(all(r["source_ref"] for r in self.conn.execute("SELECT source_ref FROM items")))
        y = calc.year_summary(self.conn, 2025)
        self.assertEqual(y["tax_paid"], kr(1500))

    def test_duplicate_detected_and_undo(self):
        p = self.preview()
        b, _ = self.commit(p)
        n = self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        p2 = self.preview()
        self.assertTrue(p2["duplicate_file"])
        # även om dubbletten tvingas igenom hoppas befintliga månader över (skip är förval)
        b2, s2 = self.commit(p2)
        self.assertEqual(s2["months_skipped"], list(range(1, 13)))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], n)
        # sammanfoga lägger inte till dubbletter
        b3, s3 = self.commit(self.preview(), strategies={str(m): "merge" for m in range(1, 13)})
        self.assertEqual(s3["items"], 0)
        with db.tx(self.conn):
            xlsx_import.undo(self.conn, b3)
            xlsx_import.undo(self.conn, b2)
            xlsx_import.undo(self.conn, b)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM months").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM debts").fetchone()[0], 0)

    def test_replace_and_undo_restores(self):
        mid, _ = db.get_or_create_month(self.conn, 2025, 1)
        self.conn.execute("INSERT INTO items(month_id, kind, label, budget) VALUES(?,?,?,?)", (mid, "bill", "Egen", 123))
        b, s = self.commit(self.preview(), strategies={"1": "replace"})
        self.assertEqual(s["months_replaced"], 1)
        self.assertIsNone(self.conn.execute("SELECT 1 FROM items WHERE label='Egen'").fetchone())
        with db.tx(self.conn):
            xlsx_import.undo(self.conn, b)
        self.assertEqual(self.conn.execute("SELECT budget FROM items WHERE label='Egen'").fetchone()[0], 123)

    def test_decisions(self):
        p = self.preview()
        h14 = next(f for f in p["flags"] if f["type"] == "review" and f["sheet"] == "3")
        out = next(f for f in p["flags"] if f["ref"] == "H34")
        self.commit(p, decisions={h14["id"]: "bill", out["id"]: "bill"})
        _, _, m3 = calc.month_summary(self.conn, 2025, 3)
        self.assertEqual(m3["disposable"], kr(13000))   # användaren valde äldre hantering
        _, _, m5 = calc.month_summary(self.conn, 2025, 5)
        self.assertEqual(m5["bills_total"], kr(15350))

    def test_broken_files(self):
        for bad in (b"", b"not a zip at all", b"PK\x03\x04garbage"):
            with self.assertRaises(xlsx_import.ImportFailure):
                xlsx_import.analyze(bad, 2025)
        buf = io.BytesIO()
        wb = openpyxl.Workbook()
        wb.active.title = "Annat"
        wb.save(buf)
        with self.assertRaises(xlsx_import.ImportFailure):
            xlsx_import.analyze(buf.getvalue(), 2025)

    def test_moved_rows_and_mapping(self):
        wb = openpyxl.load_workbook(XLSX)
        ws = wb["1"]
        ws.insert_rows(1)  # flytta allt ett steg ned
        buf = io.BytesIO()
        wb.save(buf)
        mapping = {"gross": {"row": 3}, "income": {"rows": [[5, 15]]}, "fixed": {"rows": [[3, 14], [17, 33]]},
                   "review": {"rows": [[15, 16]]}, "subs": {"rows": [[3, 31]]}, "debts": {"rows": [[3, 16]]},
                   "autogiro": {"rows": [[21, 31]]}, "living": {"row": 21}, "transport": {"row": 23},
                   "tax": {"row": 24}}
        p = xlsx_import.analyze(buf.getvalue(), 2025, mapping)
        m1 = p["months"][0]
        self.assertEqual(m1["fields"]["gross"], kr(40000))
        self.assertEqual(sum(i["amount"] for i in m1["items"] if i["group"] == "income"), kr(32000))
        # utan mappning hittas flyttade etiketter via ankare
        p2 = xlsx_import.analyze(buf.getvalue(), 2025)
        self.assertTrue(any(f["type"] == "moved_row" and f["sheet"] == "1" for f in p2["flags"]))
        with self.assertRaises(xlsx_import.ImportFailure):
            xlsx_import.validate_mapping({"gross": {"value": "1"}})

    def test_export_and_reimport_roundtrip(self):
        self.commit(self.preview())
        before = [calc.month_summary(self.conn, 2025, m)[2] for m in range(1, 13)]
        data = xlsx_export.build(self.conn, 2025)
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        self.assertEqual(len(wb.sheetnames), 19)
        self.assertEqual(wb["1"]["C21"].value, 14500)       # sparat resultat finns
        self.assertEqual(wb["3"]["C21"].value, 14500)       # H14 ingår inte i H33
        # återimport till annat år
        p = xlsx_import.analyze(data, 2030, None, "export.xlsx", self.conn)
        self.assertFalse([f for f in p["flags"] if f["type"] in ("outside_sum", "formula_no_cache", "year_single_month")])
        with db.tx(self.conn):
            xlsx_import.commit(self.conn, p)
        after = [calc.month_summary(self.conn, 2030, m)[2] for m in range(1, 13)]
        for k in ("income_total", "bills_total", "left", "disposable", "extra", "reserve_payments", "savings_part"):
            self.assertEqual([s[k] for s in before], [s[k] for s in after], k)

    def test_original_file_never_modified(self):
        h = hashlib.sha256(load()).hexdigest()
        self.commit(self.preview())
        with open(XLSX, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), h)

    def test_formula_evaluator_safe(self):
        ev = Evaluator(lambda s, c, r: "=__import__('os').system('x')" if (c, r) == (1, 1) else None)
        with self.assertRaises(Exception):
            ev.cell_value("x", 1, 1)


if __name__ == "__main__":
    unittest.main()
