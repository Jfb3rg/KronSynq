"""Alla celler i kompletterande blad ska bevaras och kunna nås. Alla namn och belopp är påhittade."""
import datetime
import io
import json
import time
import unittest
from unittest import mock

import openpyxl

from app import db, xlsx_export, xlsx_import
from tests.helpers import ServerMixin, TempDataMixin


def book(**sheets):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "1"
    ws["B4"], ws["C4"] = "Lön", 30000
    for name, cells in sheets.items():
        ws = wb.create_sheet(name)
        for ref, value in cells.items():
            ws[ref] = value
    return wb


def data(wb):
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class ExcelAccess(TempDataMixin, unittest.TestCase):
    def preview(self, wb):
        return xlsx_import.analyze(data(wb), 2025, None, "fiktiv.xlsx", self.conn)

    def saved(self, wb):
        with db.tx(self.conn):
            batch, _ = xlsx_import.commit(self.conn, self.preview(wb))
        return {r["name"]: json.loads(r["cells"]) for r in self.conn.execute(
            "SELECT name, cells FROM supplementary_sheets WHERE import_batch=?", (batch,))}

    def test_more_than_5000_cells_are_all_saved(self):
        got = self.saved(book(Blad2={f"A{r}": r for r in range(1, 5002)}))["Blad2"]
        self.assertEqual([c["v"] for c in got["cells"]], list(range(1, 5002)))
        self.assertEqual(got["total"], 5001)
        self.assertEqual(got["cells"][-1]["ref"], "A5001")

    def test_sparse_sheets_are_fast_and_complete(self):
        wb = book(Blad2={"A1": "Start", "XFD1048576": 12.5}, Spar1={"XFD1": 1, "A1048576": 2})
        wb["1"]["XFD1048576"] = "Långt bort"
        start = time.monotonic()
        got = self.saved(wb)
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual([(c["ref"], c["v"]) for c in got["Blad2"]["cells"]], [("A1", "Start"), ("XFD1048576", 12.5)])
        self.assertEqual([c["ref"] for c in got["Spar1"]["cells"]], ["XFD1", "A1048576"])

    def test_export_of_sparse_sheet(self):
        self.saved(book(Blad2={"A1": "Start", "XFD1048576": 12.5}))
        with mock.patch.object(openpyxl.worksheet.worksheet.Worksheet, "iter_rows",
                               side_effect=AssertionError("Läs endast ifyllda celler")):
            data_out = xlsx_export.build(self.conn, 2025)
        wb = openpyxl.load_workbook(io.BytesIO(data_out), data_only=True)
        self.assertEqual(wb["Blad2"]["XFD1048576"].value, 12.5)

    def test_limit_stops_before_anything_is_saved(self):
        wb = book(Blad2={"A1": 1, "A2": 2}, Spar1={"A1": 3, "A2": 4})
        with mock.patch.object(xlsx_import, "MAX_SUPP_CELLS", 3):
            with self.assertRaisesRegex(xlsx_import.ImportFailure, "inget har sparats"):
                self.preview(wb)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0], 0)
        with mock.patch.object(xlsx_import, "MAX_SUPP_CELLS", 4):
            self.assertEqual([s["cells"] for s in self.preview(wb)["supplementary"]], [2, 2])

    def test_values_keep_type_time_and_formula(self):
        got = self.saved(book(Blad2={"A1": 0, "A2": False, "A3": datetime.datetime(2025, 3, 4, 8, 30),
                                     "A4": datetime.datetime(2025, 3, 4), "A5": "=A1+1", "A6": "x" * 500}))["Blad2"]
        cells = {c["ref"]: c for c in got["cells"]}
        self.assertEqual([cells[f"A{n}"]["v"] for n in (1, 2, 3, 4, 6)],
                         [0, False, "2025-03-04T08:30:00", "2025-03-04", "x" * 500])
        self.assertIs(cells["A2"]["v"], False)
        self.assertEqual((cells["A5"]["f"], cells["A5"]["v"]), ("=A1+1", None))

    def test_names_differing_in_spaces_keep_both_sheets(self):
        wb = book(**{"Blad2 ": {"A1": "med"}, "Blad2": {"A1": "utan"}, "1 ": {"A1": "extra"}, " Eget ": {"A1": "eget"}})
        got = self.saved(wb)
        self.assertEqual({k: v["cells"][0]["v"] for k, v in got.items()},
                         {"Blad2 ": "med", "Blad2": "utan", "1 ": "extra", "Eget": "eget"})

    def test_unmapped_list_has_every_cell_and_full_text(self):
        wb = book()
        for r in range(100, 404):
            wb["1"][f"W{r}"] = f"{r} " + "lång text " * 10
        got = [u for u in self.preview(wb)["unmapped"] if u["ref"].startswith("W")]
        self.assertEqual(len(got), 304)
        self.assertEqual(got[-1]["value"], "403 " + "lång text " * 10)


class ExcelAccessApi(ServerMixin, unittest.TestCase):
    def test_api_returns_every_saved_cell(self):
        self.c.setup()
        raw = data(book(Blad2={f"A{r}": r for r in range(1, 5002)}))
        with db.tx(self.conn):
            batch, _ = xlsx_import.commit(self.conn, xlsx_import.analyze(raw, 2025, None, "fiktiv.xlsx", self.conn))
        status, got, _ = self.c.req("GET", f"/api/imports/{batch}/sheets/Blad2")
        self.assertEqual((status, len(got["cells"]), got["total"], got["cells"][-1]["ref"]), (200, 5001, 5001, "A5001"))


if __name__ == "__main__":
    unittest.main()
