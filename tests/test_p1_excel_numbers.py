"""Punkterna 04–06: felskrivna belopp, tomma celler i formler och exakta ören. Alla värden är påhittade."""
import io
import itertools
import json
import os
import unittest
from decimal import Decimal

import openpyxl

from app import money, xlsx_export, xlsx_import
from app.formula import Evaluator, FormulaError
from app.xlsx_util import evaluate_workbook, save_with_cache
from tests import test_ui
from tests.helpers import ROOT, ServerMixin, kr
from tests.test_excel_review import STOP, Base

VALID = {
    "1 234,56": 123456, "1.234,56": 123456, "1,234.56": 123456, "1234,56": 123456, "1234.56": 123456,
    "1\u00a0234\u00a0567,89": 123456789, "1\u202f234,5": 123450, "1\u2009234": 123400, "1'234.50": 123450, "1’234’567": 123456700,
    "1.234.567,89": 123456789, "1,234,567.89": 123456789, "1.234": 123400, "1.234.567": 123456700, "1,234,567": 123456700,
    "12.5": 1250, "12,": 1200, ",5": 50, ".5": 50, "0": 0, "-0": 0, "007": 700,
    # En ensam grupp efter komma är ett svenskt decimaltal. Noll kan aldrig inleda en tusentalsgrupp.
    "1,234": 123, "0,125": 13, "0.125": 13, "0.005": 1, "0,0049999999999999999999999999999999999": 0,
    "−500 kr": -50000, "–500": -50000, "- 500": -50000, "+500": 50000, "(1 234,50)": -123450, "500:-": 50000,
    "1 234,50 SEK": 123450, "−0,005": -1, "-0,0049": 0,
}
INVALID = [
    "1..5", "1.2.3", "1,,5", "1,2,3", "12,3,4", "1.23.456", "1.2345.678", "1234.567,89", "1234,567.89", "12.34,56", "12,34.56",
    "1.234,56,7", "1.234.56", "1,234.567.890", "1.234,567.89", "0.123.456", "1 23", "12 34,50", "1 2345", "1234 567", "1 234 56",
    "1 234.567.890", "1 234'567", "1 234 ,50", "1 234, 50", "1.234 567", "--5", "+-5", "(-5)", "5-", "()", "-", "kr", ".", ",", "1e3", "abc",
    "1_000", "١٢", "NaN", "Infinity", "5 5 kr",
]


class Amounts(unittest.TestCase):
    def test_valid(self):
        for text, ore in VALID.items():
            with self.subTest(text=text):
                self.assertEqual(money.to_ore(text), ore)

    def test_invalid(self):
        for text in INVALID:
            with self.subTest(text=text), self.assertRaises(money.AmountError):
                money.to_ore(text)

    def test_shown_amounts_can_be_read_back(self):
        for ore in (0, 1, -1, 99, -100, 123456, -99999999, 10**15, -10**15):
            self.assertEqual((money.to_ore(money.fmt(ore)), money.to_ore(money.fmt(ore, False))), (ore, ore))

    def test_numbers(self):
        for value, ore in ((0.1 + 0.2, 30), (0.005, 1), (-0.005, -1), (1.005, 101), (Decimal("1.005"), 101), (7, 700),
                           (Decimal("0.00499999999999999999999999999999999999"), 0)):
            self.assertEqual(money.to_ore(value), ore)
        for value in (True, float("nan"), float("inf"), Decimal("NaN"), Decimal("-Infinity"), 10**16, 1e300, "9" * 5000):
            with self.subTest(value=str(value)[:20]), self.assertRaises(money.AmountError):
                money.to_ore(value)


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class Browser(unittest.TestCase):
    """Prova webbläsarens verkliga beloppstolkning och jämför med serverns svar."""

    @classmethod
    def setUpClass(cls):
        driver = test_ui.sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        browser = driver.chromium.launch()
        cls.addClassCleanup(browser.close)
        cls.page = browser.new_page()
        cls.page.add_script_tag(path=os.path.join(ROOT, "static", "core.js"))

    def parse(self, texts):
        # Skicka en JSON-sträng i stället för hundratusentals enskilda Playwright-objekt.
        result = self.page.evaluate("""s => JSON.stringify(JSON.parse(s).map(t => {
          try { const v = parseKr(t); return Object.is(v, -0) ? "minus noll" : v; }
          catch (e) { return "fel"; }
        }))""", json.dumps(texts))
        return json.loads(result)

    def test_same_rules_as_server(self):
        self.assertEqual(self.parse([*VALID, *INVALID]), [*VALID.values(), *["fel"] * len(INVALID)])
        self.assertEqual(self.parse([None, "", "  ", "9" * 40]), [None, None, None, "fel"])

    def test_same_answer_for_all_short_combinations(self):
        parts = ("1", "0", "234", "56", ".", ",", " ", "-", "'", "(", ")", "kr")
        texts = ["".join(x) for n in range(1, 6) for x in itertools.product(parts, repeat=n)]

        def server(text):
            try:
                return money.to_ore(text)
            except money.AmountError:
                return "fel"
        diff = [(t, a, b) for t, a, b in zip(texts, self.parse(texts), map(server, texts)) if a != b]
        self.assertEqual(diff[:5], [])


class Formulas(unittest.TestCase):
    def value(self, formula, **cells):
        def get(sheet, c, r):
            return cells.get(f"{openpyxl.utils.get_column_letter(c)}{r}")
        return Evaluator(get).evaluate(formula, "1")

    def ore(self, formula, **cells):
        return money.to_ore(self.value(formula, **cells))

    def test_empty_references(self):
        for args in ("A1,A2", "A1;A2", "A1:A2", "A2,A1", "(A1),(A2)", "A1,A2:A9", "$A$1,'1'!A2"):
            for name in ("AVERAGE", "MEDEL", "MIN", "MAX", "SUM", "SUMMA"):
                with self.subTest(formula=f"{name}({args})"):
                    self.assertEqual(self.value(f"={name}({args})", A1=12), 12)
        self.assertEqual(self.value("=MAX(A1,A2)", A1=-12), -12)
        self.assertEqual(self.value("=AVERAGE(A1,A2,A3,A4)", A1=12, A2=0, A3="text", A4=True), 6)  # en skriven nolla räknas

    def test_nothing_to_average_is_unknown(self):
        for formula in ("=AVERAGE(A1,A2)", "=AVERAGE(A1:A2)", "=MEDEL(A1)", "=AVERAGE()", "=1+AVERAGE(A1)"):
            with self.subTest(formula=formula), self.assertRaises(FormulaError):
                self.value(formula)
        for formula in ("=MIN(A1,A2)", "=MAX(A1:A2)", "=SUM(A1)"):  # som i Excel
            self.assertEqual(self.value(formula), 0)

    def test_an_empty_cell_in_an_expression_is_zero(self):
        self.assertEqual(self.value("=AVERAGE(A1,A2+0)", A1=12), 6)
        self.assertEqual(self.value("=A1+A2", A1=12), 12)

    def test_errors_in_cells_are_not_hidden(self):
        for formula in ("=SUM(A1,A2)", "=SUM(A1:A2)", "=A1+A2"):
            with self.subTest(formula=formula), self.assertRaises(FormulaError):
                self.value(formula, A1=1, A2="#DIV/0!")

    def test_exact_ore(self):
        for formula, ore in {"=0.145-0.14": 1, "=0.14-0.145": -1, "=-(0.145-0.14)": -1, "=1.005*1": 101, "=0.01/3*1.5": 1,
                             "=-0.01/3*1.5": -1, "=1/3*3": 100, "=1/3": 33, "=2/3": 67, "=0.1*3-0.3": 0, "=1/200": 1,
                             "=SUM(0.1,0.2)-0.295": 1, "=AVERAGE(0.004,0.006)": 1}.items():
            with self.subTest(formula=formula):
                self.assertEqual(self.ore(formula), ore)
        self.assertEqual(self.ore("=A1-A2", A1=0.145, A2=0.14), 1)
        self.assertEqual(self.ore("=SUM(A1:A3)", A1=0.1, A2=0.2, A3=-0.295), 1)
        self.assertEqual(self.ore("=A3*1.5", A1=0.01, A2=3, A3="=A1/A2"), 1)  # delresultat avrundas inte

    def test_result_types(self):
        self.assertIs(type(self.value("=10/2")), int)
        self.assertIs(type(self.value("=1/8")), Decimal)

    def test_growth_is_limited(self):
        cells = {"A1": 3, **{f"A{n}": f"=A{n - 1}*A{n - 1}" for n in range(2, 60)}}
        for formula in ("=A59", "=1/A59", "=" + "9" * 5000, "=0." + "0" * 5000 + "1"):
            with self.subTest(formula=formula[:9]), self.assertRaises(FormulaError):
                self.value(formula, **cells)


class Workbook(Base):
    """Formler utan sparat resultat, genom import, export och återimport."""
    def book(self, **cells):
        wb = openpyxl.Workbook()
        wb.active.title = "1"
        for cell, value in cells.items():
            wb["1"][cell] = value
        out = io.BytesIO()
        wb.save(out)  # inget sparat resultat
        return out.getvalue()

    def test_exact_amounts_round_trip(self):
        data = self.book(B4="Lön", C4="=30000+0.145-0.14", G2="Plus", H2="=0.145-0.14", G3="Minus", H3="=0.14-0.145",
                         G4="Delat", H4="=0.01/3*1.5", G5="Flera delar", H5="=SUM(P1:P3)", G6="Tredjedel", H6="=100/3",
                         P1=0.1, P2=0.2, P3=-0.295)
        p = self.preview(data)
        json.dumps(xlsx_import.public_preview(p), allow_nan=False)
        self.assertIn("0.005", next(f["text"] for f in self.flags(p, "formula_no_cache") if f["ref"] == "H2"))
        self.commit(p)
        expected = {"Lön": 3000001, "Plus": 1, "Minus": -1, "Delat": 1, "Flera delar": 1, "Tredjedel": 3333}
        self.assertEqual({i["label"]: i["budget"] for i in self.items() if i["kind"] != "reserve_alloc"}, expected)
        again = self.preview(self.export(), 2030)
        self.commit(again, {f["id"]: "accept" for f in self.flags(again, "year_mismatch")})
        self.assertEqual({i["label"]: i["budget"] for i in self.items(2030) if i["kind"] != "reserve_alloc"}, expected)

    def test_empty_average_must_be_chosen(self):
        p = self.preview(self.book(B4="Lön", C4=30000, G2="Snitt", H2="=AVERAGE(P1,P2)", G3="Känt", H3="=AVERAGE(P3,P4)", P3=12))
        flag, = self.flags(p, "unknown_value")
        self.assertEqual((flag["ref"], flag["default"]), ("H2", STOP))
        self.stopped(p, "Snitt")
        self.commit(p, {flag["id"]: "ignore"})
        self.assertEqual({i["label"]: i["budget"] for i in self.items(kind="bill")}, {"Känt": kr(12)})

    def test_misspelled_text_is_reported_and_keeps_existing_amount(self):
        self.add("bill", "Hyra", kr(5000))
        p = self.preview(self.book(B4="Lön", C4=30000, G2="Hyra", H2="1.2.3", G3="El", H3="1.234,56", G4="Vatten", H4="1 23"))
        self.assertEqual([f["ref"] for f in self.flags(p, "text_amount")], ["H2", "H4"])
        self.commit(p, strategy="merge")
        self.assertEqual({i["label"]: i["budget"] for i in self.items(kind="bill")}, {"Hyra": kr(5000), "El": 123456})

    def test_formula_text_in_label_and_note(self):
        p = self.preview(self.book(B4="=10/4", C4=30000, D4="=50/2"))
        item, = p["months"][0]["items"]
        self.assertEqual((item["label"], item["pay_day"]), ("2.5", 25))
        json.dumps(xlsx_import.public_preview(p))

    def test_saved_results_are_plain_numbers(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws["A1"], ws["A2"], ws["A3"], ws["A4"] = "=0.145-0.14", "=1/3", "=10/2", "=AVERAGE(B1,B2)"
        values = evaluate_workbook(wb)[ws.title]
        self.assertEqual(values, {"A1": 0.005, "A2": 1 / 3, "A3": 5})
        self.assertEqual({type(v) for v in values.values()}, {int, float})
        saved = openpyxl.load_workbook(io.BytesIO(save_with_cache(wb)), data_only=True).active
        self.assertEqual((saved["A1"].value, saved["A3"].value, saved["A4"].value), (0.005, 5, None))

    def test_supplementary_formula_in_export(self):
        wb = openpyxl.load_workbook(io.BytesIO(self.book(B4="Lön", C4=30000)))
        wb.create_sheet("Blad2")["A1"] = "=0.145-0.14"
        wb["Blad2"]["A2"] = "=AVERAGE(C1,C2)"
        out = io.BytesIO()
        wb.save(out)
        self.commit(self.preview(out.getvalue()))
        data, _, notes = xlsx_export.build_report(self.conn, 2025)
        self.assertEqual(openpyxl.load_workbook(io.BytesIO(data))["Blad2"]["A1"].value, 0.005)
        self.assertTrue(any("0.145-0.14 = 0.005" in n for n in notes))
        self.assertTrue(any("saknar känt resultat" in n and "A2" in n for n in notes))


class Api(ServerMixin, unittest.TestCase):
    def test_preview_and_commit_over_http(self):
        self.c.setup()
        wb = openpyxl.Workbook()
        wb.active.title = "1"
        for cell, value in {"B4": "Lön", "C4": "=30000/7", "G2": "El", "H2": "=0.145-0.14", "S9": "=1/3"}.items():
            wb["1"][cell] = value
        out = io.BytesIO()
        wb.save(out)
        code, p, _ = self.c.req("POST", "/api/import/preview?filename=fiktiv.xlsx&year=2025", raw=out.getvalue())
        self.assertEqual(code, 200, p)
        code, done, _ = self.c.req("POST", "/api/import/commit", {"token": p["token"], "decisions": {
            f["id"]: f["default"] for f in p["flags"] if f["options"]}, "strategies": {}})
        self.assertEqual(code, 200, done)
        code, month, _ = self.c.req("GET", "/api/month/2025/1")
        self.assertEqual({i["label"]: i["budget"] for i in month["items"]}["El"], 1)


if __name__ == "__main__":
    unittest.main()
