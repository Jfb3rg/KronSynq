"""Punkt 07: dragningsdatum för autogiro genom Excel. Alla namn, belopp och datum är påhittade."""
import io
import json
import unittest
from datetime import datetime

import openpyxl

from app import calc, db, planning, xlsx_import
from app.xlsx_util import DEBIT_START, META_COLUMNS, MIXED, move_years, read_debit, save_with_cache
from tests.helpers import ServerMixin, kr
from tests.test_excel041 import Base041
from tests.test_excel_review import COL, STOP

DEBIT = [key for key in META_COLUMNS if "debit" in key]


def edited(data, change):
    wb = openpyxl.load_workbook(io.BytesIO(data))
    change(wb)
    return save_with_cache(wb)


def older(wb):
    """Som en export från före ändringen: dragningskolumnerna finns inte."""
    for name in map(str, range(1, 13)):
        for key in DEBIT:
            for cell in wb[name][COL[key]]:
                cell.value = None


class Debit(Base041):
    def setUp(self):
        super().setUp()
        self.trip = self.account("Resa")

    def reimport(self, data=None, year=2025, clear=True, **types):
        """Läser in i en tom databas för samma år, eller i ett annat år."""
        data = data or self.export()
        if clear and year == 2025:
            self.conn.execute("DELETE FROM months")
        p = self.preview(data, year)
        json.dumps(xlsx_import.public_preview(p), allow_nan=False)
        self.commit(p, self.choices(p, year_mismatch="accept", **types))
        return p

    def dates(self, year=2025, month=1):
        return {i["label"]: (i["due_date"], i["anchor_day"]) for i in self.items(year, month)}

    def state(self, today, year=2025, month=1):
        return {i["label"]: calc.debit_status(i, {"year": year, "month": month}, today) for i in self.items(year, month)}

    def debit_warnings(self, p):
        return [w for w in p["warnings"] if "autogiron dras" in w]


class RoundTrip(Debit):
    def test_reported_case(self):
        """Den 8 januari är en dragning den 27 januari inte betald."""
        self.add("autogiro", "Larm", kr(567), due_date="2025-01-27")
        self.add("autogiro", "Vatten", kr(100))
        p = self.reimport()
        self.assertEqual(self.debit_warnings(p), [])
        self.assertEqual(self.dates(), {"Larm": ("2025-01-27", None), "Vatten": (None, None)})
        self.assertEqual(self.state("2025-01-08"), {"Larm": "pending", "Vatten": "automatic"})
        self.assertEqual(self.state("2025-01-27")["Larm"], "automatic")
        self.assertTrue(all(i["paid"] == 0 and i["actual"] is None for i in self.items()))

    def test_every_kind_of_automatic_payment(self):
        loan, fund = self.debt("Billån"), self.account("Fond", "savings")
        method = dict(method="autogiro")
        self.add("bill", "Hyra", kr(5000), due_date="2025-01-28", **method)
        self.add("debt_payment", "Billån", kr(900), due_date="2025-01-25", debt_id=loan, amort=kr(700), interest=kr(200), **method)
        self.add("card_sub", "Film", kr(99), due_date="2025-01-12", **method)
        self.add("autogiro", "Larm", kr(65), due_date="2025-01-19")
        self.add("savings_transfer", "Fond", kr(500), due_date="2025-01-26", account_id=fund, **method)
        self.add("card_invoice", "Kort", kr(700), due_date="2025-02-01", **method)
        self.add("reserve_payment", "Biljett", kr(800), due_date="2025-01-15", account_id=self.trip, **method)
        self.add("reserve_payment", "Fordonsskatt", kr(1500), due_date="2025-01-31", account_id=self.tax, payment_class="tax", **method)
        self.add("reserve_payment", "Linser", kr(150), account_id=self.tax, payment_class="lenses", **method)
        rows, dates = self.rows(), self.dates()
        p = self.reimport()
        self.assertEqual((self.debit_warnings(p), self.flags(p, "debit_date")), ([], []))
        self.assertEqual((self.rows(), self.dates()), (rows, dates))

    def test_manual_payments_get_no_rule(self):
        self.add("bill", "El", kr(400), due_date="2025-01-28", method="e-faktura")
        self.add("autogiro", "Larm", kr(65), due_date="2025-01-19", method="kort")
        data = self.export()
        ws = openpyxl.load_workbook(io.BytesIO(data))["1"]
        self.assertEqual([c.value for key in DEBIT for c in ws[COL[key]][1:] if c.value], [])
        p = self.reimport(data)
        self.assertEqual(self.debit_warnings(p), [])
        self.assertEqual(self.dates(), {"El": (None, None), "Larm": (None, None)})

    def test_date_outside_the_month_and_zero_amount(self):
        self.add("autogiro", "Nyår", kr(65), month=12, due_date="2026-01-02")
        self.add("autogiro", "Tidig", kr(66), month=12, due_date="2025-11-30")
        self.add("autogiro", "Vilande", 0, month=12, due_date="2025-12-15")
        before = self.dates(month=12)
        self.reimport()
        self.assertEqual(self.dates(month=12), before)
        self.assertEqual(self.state("2025-12-31", month=12), {"Nyår": "pending", "Tidig": "automatic", "Vilande": "empty"})

    def test_edited_dates_in_excel(self):
        for n in range(4):
            self.add("autogiro", f"Tjänst {n}", kr(100 + n), due_date="2025-01-10")

        def change(wb):
            for row, value in zip(range(20, 24), (datetime(2025, 1, 27), "2025-01-28 ", "från  Månadens början", None)):
                wb["1"][f"{COL['debit_autogiro']}{row}"] = value
        p = self.reimport(edited(self.export(), change))
        self.assertEqual([d for d, _ in self.dates().values()], ["2025-01-27", "2025-01-28", None, None])
        warning, = self.debit_warnings(p)
        self.assertIn("1!O23.", warning)
        self.assertNotIn("O22", warning)

    def test_unreadable_date_must_be_chosen(self):
        self.add("autogiro", "Larm", kr(65), due_date="2025-01-19")
        good = self.export()
        self.conn.execute("DELETE FROM months")
        for value in ("27 januari", "2025-02-30", "2025-13-01", 45000, "1700-01-01", "2025-01-19 kanske"):
            with self.subTest(value=value):
                p = self.preview(edited(good, lambda wb: wb["1"].__setitem__(f"{COL['debit_autogiro']}20", value)))
                flag, = self.flags(p, "debit_date")
                self.assertEqual((flag["ref"], flag["default"]), ("O20", STOP))
                self.assertIn(flag["id"], self.planned(p)["open"])
                self.stopped(p, "dragningsdatum", self.choices(p))
        batch, _ = self.commit(p, self.choices(p, debit_date="start"))
        self.assertEqual(self.dates(), {"Larm": (None, None)})
        self.undo(batch)


class Bundles(Debit):
    def fill(self):
        for n in range(16):
            self.add("autogiro", f"Tjänst {n}", kr(100 + n), due_date=f"2025-01-{n + 10}" if n % 3 else None)
        for n in range(40):
            self.add("card_sub", f"Film {n}", kr(10 + n), method="autogiro", due_date=f"2025-01-{n % 28 + 1:02d}")
        for n in range(35):
            self.add("bill", f"Avgift {n}", kr(200 + n), method="autogiro", due_date="2025-01-31")
        for n in range(16):
            self.debt(f"Lån {n}", kr(1000 + n))

    def test_parts_keep_their_dates(self):
        self.fill()
        rows, dates = self.rows(), self.dates()
        data = self.export()
        self.assertTrue(all(f"och {COL['part_debit']}." in n for n in self.notes(data) if "Delposterna finns" in n))
        ws = openpyxl.load_workbook(io.BytesIO(data))["1"]
        self.assertEqual((ws[f"{COL['debit_autogiro']}30"].value, ws[f"{COL['debit_fixed']}32"].value), (MIXED, "2025-01-31"))
        p = self.reimport(data)
        self.assertEqual((self.debit_warnings(p), self.flags(p, "debit_date", "merged_row")), ([], []))
        self.assertEqual((self.rows(), self.dates()), (rows, dates))

    def test_changed_sum_as_one_item(self):
        self.fill()
        data = edited(self.export(), lambda wb: [wb["1"].__setitem__(c, 9999) for c in ("O30", "H32")])
        p = self.reimport(data, merged_row="total")
        texts = {f["ref"]: f["text"] for f in self.flags(p, "merged_row")}
        self.assertIn("från månadens början", texts["O30"])
        self.assertNotIn("från månadens början", texts["H32"])  # delposterna har samma datum
        dates = {i["source_ref"]: i["due_date"] for i in self.items()}
        self.assertEqual((dates["1!O30"], dates["1!H32"]), (None, "2025-01-31"))

    def test_tax_payments_on_different_days(self):
        for label, day in (("Skatt bil", 10), ("Skatt mc", 20)):
            self.add("reserve_payment", label, kr(300), account_id=self.tax, payment_class="tax", method="autogiro",
                     due_date=f"2025-01-{day}")
        dates, data = self.dates(), self.export()
        ws = openpyxl.load_workbook(io.BytesIO(data))["1"]
        self.assertEqual([ws[f"{c}14"].value for c in ("H", "AA", COL["debit_fixed"])], [600, "autogiro", MIXED])
        self.assertEqual(sum("olika dragningsdatum" in n for n in self.notes(data)), 1)
        self.reimport(data)
        self.assertEqual(self.dates(), dates)

    def test_tax_payments_on_the_same_day_share_the_cell(self):
        for label in ("Skatt bil", "Skatt mc"):
            self.add("reserve_payment", label, kr(300), account_id=self.tax, payment_class="tax", method="autogiro", due_date="2025-01-10")
        self.reimport()
        self.assertEqual(self.dates(), {"Fordonsskatt": ("2025-01-10", None)})


class Years(Debit):
    def test_leap_day_and_original_day(self):
        self.add("autogiro", "Skottdag", kr(50), 2028, 2, due_date="2028-02-29")
        self.add("autogiro", "Sista", kr(60), 2028, 2, due_date="2028-02-29", anchor_day=31)
        self.add("autogiro", "Mitten", kr(70), 2028, 2, due_date="2028-02-10")
        data = self.export(2028)
        self.conn.execute("DELETE FROM months")
        for year, expected in ((2028, {"Skottdag": ("2028-02-29", None), "Sista": ("2028-02-29", 31), "Mitten": ("2028-02-10", None)}),
                               (2027, {"Skottdag": ("2027-02-28", 29), "Sista": ("2027-02-28", 31), "Mitten": ("2027-02-10", None)}),
                               (2032, {"Skottdag": ("2032-02-29", None), "Sista": ("2032-02-29", 31), "Mitten": ("2032-02-10", None)})):
            p = self.reimport(data, year, clear=False)
            self.assertEqual(self.dates(year, 2), expected)
            self.assertEqual(["Dragningsdatum" in f["text"] for f in self.flags(p, "year_mismatch")], [True] * (year != 2028))
        # Ett år utan skottdag får tillbaka den 29:e när filen läses in i ett skottår.
        self.reimport(self.export(2027), 2036, clear=False)
        self.assertEqual(self.dates(2036, 2)["Skottdag"], ("2036-02-29", None))

    def test_original_day_survives_the_next_copy(self):
        self.add("autogiro", "Sista", kr(60), month=2, due_date="2025-02-28", anchor_day=31)
        self.reimport()
        item, = self.items(month=2)
        self.assertEqual(planning.move_due_date(item, (2025, 2), (2025, 3))[0].isoformat(), "2025-03-31")

    def test_shift_over_new_year(self):
        self.add("autogiro", "Nyår", kr(65), month=12, due_date="2026-01-02")
        self.add("autogiro", "Början", kr(65), month=1, due_date="2024-12-30")
        data = self.export()
        self.reimport(data, 2030)
        self.assertEqual((self.dates(2030, 12)["Nyår"][0], self.dates(2030, 1)["Början"][0]), ("2031-01-02", "2029-12-30"))
        self.assertEqual(self.state("2030-12-31", 2030, 12), {"Nyår": "pending"})

    def test_text_rules(self):
        self.assertEqual(read_debit(DEBIT_START), (None, None))
        self.assertEqual(read_debit("2027-02-28, ursprungligen dag 31"), ("2027-02-28", 31))
        self.assertEqual(read_debit("2027-02-10, ursprungligen dag 31"), ("2027-02-10", None))  # datumet har ändrats
        self.assertEqual(move_years("2100-02-28", 29, -4), ("2096-02-29", None))
        self.assertEqual(move_years("2096-02-29", None, 4), ("2100-02-28", 29))  # 2100 är inget skottår


class Older(Debit):
    def fill(self):
        for n in range(3):
            self.add("autogiro", f"Tjänst {n}", kr(100 + n), due_date="2025-01-27")
        self.add("bill", "Hyra", kr(5000), method="autogiro", due_date="2025-01-28")
        self.add("bill", "El", kr(400), method="e-faktura")
        self.add("autogiro", "Vilande", 0)

    def test_unknown_rule_is_shown(self):
        self.fill()
        p = self.reimport(edited(self.export(), older))
        warning, = self.debit_warnings(p)
        for cell in ("1!H2", "1!O20", "1!O21", "1!O22"):
            self.assertIn(cell, warning)
        self.assertNotIn("O23", warning)
        self.assertNotIn("H3", warning)
        self.assertIn("säkerhetskopia", warning)
        self.assertEqual({d for d, _ in self.dates().values()}, {None})

    def test_oldest_exports(self):
        def oldest(wb):
            older(wb)
            for name in map(str, range(1, 13)):
                wb[name].delete_cols(openpyxl.utils.column_index_from_string("AA"), 60)
        self.fill()
        for edit, n in ((oldest, 3), (self.without_parts, 4)):
            p = self.preview(edited(self.export(), edit), 2025)
            warning, = self.debit_warnings(p)
            self.assertEqual(warning.count("1!"), n)

    def test_many_rows_are_shortened(self):
        for n in range(1, 13):
            self.add("autogiro", "Larm", kr(65), month=n)
        warning, = self.debit_warnings(self.preview(edited(self.export(), older), 2030))
        self.assertIn("och 2 till", warning)

    def test_ordinary_workbook_and_export_without_autogiro(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "1"
        ws["B4"], ws["C4"], ws["N20"], ws["O20"] = "Lön", 30000, "Larm", 65
        self.assertEqual(self.debit_warnings(self.preview(wb)), [])
        self.add("bill", "El", kr(400), method="kort")
        self.assertEqual(self.debit_warnings(self.preview(edited(self.export(), older))), [])


class Existing(Debit):
    def setUp(self):
        super().setUp()
        self.add("autogiro", "Larm", kr(567), due_date="2025-01-27")
        self.data = self.export()

    def test_replace_with_same_dates_loses_nothing(self):
        p = self.preview(self.data)
        self.assertEqual(self.flags(p, "replace_links"), [])
        self.assertEqual(self.planned(p)["replace"]["losses"], 0)
        batch, _ = self.commit(p, self.choices(p), "replace")
        self.assertEqual(self.dates(), {"Larm": ("2025-01-27", None)})
        self.undo(batch)
        self.assertEqual(self.dates(), {"Larm": ("2025-01-27", None)})

    def test_replace_shows_changed_and_unknown_date(self):
        self.conn.execute("UPDATE items SET due_date='2025-01-20'")
        for data, text in ((self.data, "Datumet 2025-01-20 blir 2025-01-27"), (edited(self.data, older), "Datumet 2025-01-20 försvinner")):
            p = self.preview(data)
            flag, = self.flags(p, "replace_links")
            self.assertIn("dragningsdatum 2025-01-20 för 'Larm'", flag["text"])
            self.assertEqual(self.planned(p)["replace"]["changed"][0]["details"], [text])
            self.stopped(p, "Ersätt", self.choices(p), "replace")
        self.conn.execute("UPDATE items SET due_date=NULL")
        p = self.preview(self.data)
        self.assertEqual(self.planned(p)["replace"]["changed"][0]["details"], ["Datumet 2025-01-27 läggs till"])

    def test_merge_keeps_and_shows_the_app_date(self):
        self.conn.execute("UPDATE items SET due_date='2025-01-20'")
        p = self.preview(self.data)
        reason = p["merge_plan"][0]["rows"][0]["reason"]
        self.assertIn("dragning 2025-01-20 i appen behålls (2025-01-27 i filen)", reason)
        _, summary = self.commit(p, self.choices(p), "merge")
        self.assertEqual((summary["items"], self.dates()), (0, {"Larm": ("2025-01-20", None)}))
        older_reason = self.preview(edited(self.data, older))["merge_plan"][0]["rows"][0]["reason"]
        self.assertNotIn("dragning", older_reason)

    def test_added_by_merge(self):
        self.conn.execute("UPDATE items SET label='Annat', budget=1")
        p = self.preview(self.data)
        self.commit(p, self.choices(p, merge_conflict="add"), "merge")
        self.assertEqual(self.dates()["Larm"], ("2025-01-27", None))


class Api(ServerMixin, unittest.TestCase):
    def test_export_and_import_over_http(self):
        self.c.setup()
        mid = db.get_or_create_month(self.conn, 2030, 1)[0]
        self.conn.execute("INSERT INTO items(month_id,kind,label,budget,due_date) VALUES(?,'autogiro','Larm',56700,'2030-01-27')", (mid,))
        self.conn.commit()
        code, data, _ = self.c.req("GET", "/api/export/2030.xlsx")
        self.assertEqual(code, 200)
        code, p, _ = self.c.req("POST", "/api/import/preview?filename=kronsynq-2030.xlsx&year=2031", raw=data)
        self.assertEqual(code, 200, p)
        code, done, _ = self.c.req("POST", "/api/import/commit", {"token": p["token"], "strategies": {}, "decisions": {
            f["id"]: "accept" if f["type"] == "year_mismatch" else f["default"] for f in p["flags"] if f["options"]}})
        self.assertEqual(code, 200, done)
        _, month, _ = self.c.req("GET", "/api/month/2031/1")
        item, = month["items"]
        self.assertEqual((item["due_date"], item["payment_state"]), ("2031-01-27", "pending"))


if __name__ == "__main__":
    unittest.main()
