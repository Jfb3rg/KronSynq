"""Releasegranskningens punkt 4: betalsätt på kortfakturor och reservbetalningar genom Excel. Allt är påhittat."""
import io
import unittest

import openpyxl

from app import calc, xlsx_import
from app.xlsx_util import META_COLUMNS, MIXED, save_with_cache
from tests.helpers import kr
from tests.test_excel041 import Base041
from tests.test_excel_review import COL, STOP


def column(name):
    return openpyxl.utils.column_index_from_string(name)


def as_041(wb):
    """Som en export från 0.4.1: inget betalsätt för H14, H15 och övriga betalningar."""
    for name in map(str, range(1, 13)):
        ws = wb[name]
        ws.delete_cols(column(COL["method_extra"]))
        ws["AA14"] = ws["AA15"] = None


def as_020(wb):
    """Som en tidig export: inga betalsättskolumner alls och inga tekniska uppgifter."""
    for name in map(str, range(1, 13)):
        wb[name].delete_cols(column("AA"), 60)


class Methods(Base041):
    def setUp(self):
        super().setUp()
        self.trip = self.account("Resa")

    def tax_payment(self, label, amount, method, cls="tax", **kw):
        self.add("reserve_payment", label, kr(amount), account_id=self.tax, payment_class=cls, method=method, **kw)

    def reimport(self, data=None, year=2030, **types):
        p = self.preview(data or self.export(), year)
        self.commit(p, self.choices(p, year_mismatch="accept", **types))
        return p

    def methods(self, year=2030):
        return {i["label"]: i["method"] for i in self.items(year)}

    def sheet(self, data):
        return openpyxl.load_workbook(io.BytesIO(data), data_only=True)["1"]


class RoundTrip(Methods):
    def test_every_method_on_invoices_and_other_reserves(self):
        for n, method in enumerate(calc.METHODS):
            self.add("card_invoice", f"Faktura {n}", kr(100 + n), method=method)
            self.add("reserve_payment", f"Biljett {n}", kr(200 + n), account_id=self.trip, method=method)
        p = self.reimport()
        self.assertFalse(self.flags(p, "method_check"))
        self.assertEqual(self.methods(), self.methods(2025))
        self.assertEqual(self.rows(2030), self.rows())

    def test_every_method_on_tax_and_lenses(self):
        for n, method in enumerate(calc.METHODS, 1):
            with self.subTest(method=method):
                self.add("net_salary", "Lön", kr(30000), month=n)
                for label, cls in (("Fordonsskatt", "tax"), ("Linser", "lenses")):
                    self.tax_payment(label, 500, method, cls, month=n)
        p = self.reimport()
        self.assertFalse(self.flags(p, "method_check"))
        for n in range(1, len(calc.METHODS) + 1):
            self.assertEqual(self.rows(2030, n), self.rows(2025, n))

    def test_same_method_keeps_one_sum(self):
        for label, amount in (("Skatt bil", 300), ("Skatt mc", 200)):
            self.tax_payment(label, amount, "autogiro")
        data = self.export()
        ws = self.sheet(data)
        self.assertEqual((ws["H14"].value, ws["AA14"].value, ws[f"{COL['merged']}14"].value), (500, "autogiro", None))
        self.reimport(data)
        self.assertEqual(self.methods(), {"Fordonsskatt": "autogiro"})

    def test_cash_flow_and_payment_lists_are_unchanged(self):
        self.add("net_salary", "Lön", kr(30000))
        self.add("card_invoice", "Kortfaktura", kr(900), method="autogiro")
        self.add("reserve_payment", "Biljett", kr(700), account_id=self.trip, method="övrigt")
        self.tax_payment("Fordonsskatt", 1500, "autogiro")
        self.reimport()
        for year in (2025, 2030):
            states = {i["label"]: calc.debit_status(i, {"year": year, "month": 1}, "2024-12-31")
                      for i in self.items(year) if i["kind"] in calc.OUTFLOW_KINDS}
            self.assertEqual(states, {"Kortfaktura": "pending", "Biljett": None, "Fordonsskatt": "pending"})


class Mixed(Methods):
    def setUp(self):
        super().setUp()
        self.tax_payment("Skatt bil", 300, "autogiro", recurring=1, note="Fiktiv anteckning")
        self.tax_payment("Skatt mc", 200, "övrigt", recurring=0)
        self.tax_payment("Månadslinser", 150, "kort", "lenses", recurring=1)
        self.tax_payment("Dagslinser", 50, "", "lenses", recurring=0)

    def test_payments_are_kept_apart_and_the_sum_is_visible(self):
        data = self.export()
        ws = self.sheet(data)
        self.assertEqual([(ws[f"H{r}"].value, ws[f"AA{r}"].value) for r in (14, 15)], [(500, MIXED), (200, MIXED)])
        self.assertEqual(sum("olika betalsätt" in n for n in self.notes(data)), 2)
        p = self.reimport(data)
        self.assertFalse(self.flags(p, "method_check", "recurring_mixed", "merged_row"))
        self.assertEqual(self.rows(2030), self.rows())

    def test_with_full_groups_on_the_same_rows(self):
        for n in range(40):
            self.add("card_sub", f"Tjänst {n}", kr(10 + n), method="kort")
        for n in range(16):
            self.debt(f"Lån {n}", kr(1000 + n))
        p = self.reimport()
        self.assertFalse(self.flags(p, "method_check", "merged_row"))
        self.assertEqual(self.rows(2030), self.rows())
        self.assertEqual(len(self.balances(2030)), 16)

    def test_moved_rows(self):
        """Fem nya rader ovanför bladets innehåll flyttar uppgifterna tillsammans."""
        data = self.export()
        wb = openpyxl.load_workbook(io.BytesIO(data))
        ws = wb["1"]
        cells = {(c.row, c.column): c.value for row in ws.iter_rows() for c in row if c.value is not None}
        for row in ws.iter_rows():
            for c in row:
                c.value = None
        shift = openpyxl.formula.translate.Translator
        for (r, c), value in cells.items():
            here = f"{openpyxl.utils.get_column_letter(c)}"
            if isinstance(value, str) and value.startswith("="):
                value = shift(value, f"{here}{r}").translate_formula(f"{here}{r + 2}")
            ws.cell(row=r + 2, column=c, value=value)
        p = self.preview(save_with_cache(wb), 2030)
        self.commit(p, self.choices(p, year_mismatch="accept", layout="accept"))
        self.assertEqual({k: v for k, v in self.methods().items() if "Skatt" in k or "linser" in k}, self.methods(2025))

    def test_changed_sum_must_be_chosen(self):
        def edit(wb):
            wb["1"]["H14"] = 600
        p = self.preview(self.export(edit=edit), 2030)
        flag, = self.flags(p, "merged_row")
        self.assertEqual((flag["ref"], flag["default"]), ("H14", STOP))
        self.stopped(p, "delposterna", self.choices(p, year_mismatch="accept"))
        self.commit(p, self.choices(p, year_mismatch="accept", merged_row="parts"))
        self.assertEqual(self.methods(), self.methods(2025))

    def test_total_can_be_used(self):
        def edit(wb):
            wb["1"]["H14"] = 600
        p = self.preview(self.export(edit=edit), 2030)
        self.commit(p, self.choices(p, year_mismatch="accept", merged_row="total"))
        rows = {i["label"]: (i["budget"], i["kind"], i["payment_class"]) for i in self.items(2030)}
        self.assertEqual(rows["Fordonsskatt"], (kr(600), "reserve_payment", "tax"))
        self.assertNotIn("Skatt bil", rows)
        self.assertIn("Månadslinser", rows)

    def test_merge_and_replace_change_nothing(self):
        before = self.rows()
        data = self.export()
        for strategy in ("merge", "replace"):
            with self.subTest(strategy=strategy):
                p = self.preview(data)
                self.assertFalse(self.flags(p, "merge_conflict"))
                batch, _ = self.commit(p, self.choices(p), strategy)
                self.assertEqual(self.rows(), before)
                self.undo(batch)
                self.assertEqual(self.rows(), before)


class Older(Methods):
    def setUp(self):
        super().setUp()
        self.add("bill", "Hyra", kr(5000), method="e-faktura")
        self.add("card_invoice", "Kortfaktura", kr(900), method="autogiro")
        self.add("reserve_payment", "Biljett", kr(700), account_id=self.trip, method="övrigt")
        self.tax_payment("Fordonsskatt", 1500, "autogiro")

    def test_041_is_read_and_missing_methods_are_reported(self):
        p = self.reimport(self.export(edit=as_041))
        flag, = self.flags(p, "method_check")
        for cell in ("H14", "X2", "X3"):
            self.assertIn(cell, flag["text"])
        self.assertEqual(self.methods(), {"Hyra": "e-faktura", "Kortfaktura": "", "Biljett": "", "Fordonsskatt": ""})
        self.assertEqual({(i["label"], i["budget"], i["account_id"]) for i in self.items(2030)},
                         {(i["label"], i["budget"], i["account_id"]) for i in self.items()})

    def test_even_older_file_without_method_columns(self):
        p = self.preview(self.export(edit=as_020), 2030)
        self.assertTrue(self.flags(p, "method_check"))
        chosen = self.choices(p, year_mismatch="accept")
        for f in self.flags(p, "account_link"):
            chosen[f["id"]] = self.option(f, "Resa") if "Resa" in f["text"] else f["default"]
        self.commit(p, chosen)
        self.assertEqual({(i["label"], i["budget"], i["kind"]) for i in self.items(2030)},
                         {(i["label"], i["budget"], i["kind"]) for i in self.items()})

    def test_merge_keeps_methods_and_replace_shows_the_loss(self):
        before = self.rows()
        p = self.preview(self.export(edit=as_041))
        self.commit(p, self.choices(p), "merge")
        self.assertEqual(self.rows(), before)
        p = self.preview(self.export(edit=as_041))
        losses = str(p["months"][0]["proposal"])
        self.assertIn("Betalsättet 'autogiro' försvinner", losses)
        self.stopped(p, "granska|bekräftar", self.choices(p), "replace")

    def test_plain_workbook_has_no_new_question(self):
        p = self.preview(self.loans(G14="Fordonsskatt", H14=500, G15="Kreditkortsfaktura", H15=900), 2031)
        self.assertFalse(self.flags(p, "method_check"))
        self.commit(p, self.choices(p))
        self.assertEqual({i["label"]: (i["kind"], i["method"]) for i in self.items(2031) if i["kind"] != "net_salary"
                          and i["kind"] != "other_income"},
                         {"Fordonsskatt": ("reserve_payment", ""), "Kreditkortsfaktura": ("card_invoice", "")})


class Edited(Methods):
    def test_method_changed_in_excel(self):
        self.add("card_invoice", "Kortfaktura", kr(900), method="autogiro")
        self.tax_payment("Fordonsskatt", 1500, "autogiro")

        def edit(wb):
            wb["1"]["AA14"], wb["1"][f"{COL['method_extra']}2"] = "Swish", "Övrigt"
        self.reimport(self.export(edit=edit))
        self.assertEqual(self.methods(), {"Fordonsskatt": "swish", "Kortfaktura": "övrigt"})

    def test_unknown_method_is_reported(self):
        self.add("card_invoice", "Kortfaktura", kr(900), method="autogiro")
        self.tax_payment("Fordonsskatt", 1500, "autogiro")

        def edit(wb):
            wb["1"]["AA14"], wb["1"][f"{COL['method_extra']}2"] = "check", "postgiro"
        p = self.reimport(self.export(edit=edit))
        self.assertEqual({f["ref"] for f in self.flags(p, "method_check")}, {"AA14", f"{COL['method_extra']}2"})
        self.assertEqual(self.methods(), {"Fordonsskatt": "", "Kortfaktura": ""})

    def test_merged_bill_rows_give_no_false_warning(self):
        for n in range(13):
            self.add("autogiro", f"Tjänst {n}", kr(100 + n), method="autogiro")
        self.assertFalse(self.flags(self.preview(self.export(), 2030), "method_check"))


if __name__ == "__main__":
    unittest.main()
