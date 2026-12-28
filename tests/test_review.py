"""Fiktiva regressioner från genomgången av månadsvyn och kassaflödet."""
import unittest

from app import calc, db, xlsx_export, xlsx_import
from tests.helpers import ServerMixin, TempDataMixin, kr
from tests.test_calc import add, base_month


class CreditTest(TempDataMixin, unittest.TestCase):
    def test_credit_invoice_and_ordinary_card_payment(self):
        for kind in ("bill", "card_sub", "autogiro"):
            add(self.conn, 2031, 1, kind, kind, kr(240), method="kreditkort")
        add(self.conn, 2031, 1, "card_invoice", "Faktura", kr(720))
        add(self.conn, 2031, 1, "bill", "Vanlig inbetalning", kr(390), method="manuell")
        sm = calc.month_summary(self.conn, 2031, 1)[2]
        self.assertEqual((sm["remaining"], sm["unpaid_count"]), (kr(1110), 2))
        self.assertEqual(sm["cashflow"]["out"], kr(1110))
        self.assertEqual(sm["bills_total"], kr(1110))
        self.assertEqual(len(sm["formulas"]["remaining"]["terms"]), 2)
        self.conn.execute("UPDATE items SET paid=1")
        sm = calc.month_summary(self.conn, 2031, 1)[2]
        self.assertEqual((sm["paid_total"], sm["real"]["out"]), (kr(1110), kr(1110)))

    def test_savings_overflow_separates_manual_and_automatic(self):
        for i in range(19):
            kind = "savings_transfer" if i % 2 else "autogiro"
            method = ("manuell", "autogiro", "kreditkort")[i % 3]
            add(self.conn, 2031, 2, kind, f"Prov {i}", kr(29 + i), method=method)
        data = xlsx_export.build(self.conn, 2031)
        with db.tx(self.conn):
            xlsx_import.commit(self.conn, xlsx_import.analyze(data, 2032))
        before, after = [calc.month_summary(self.conn, y, 2)[2] for y in (2031, 2032)]
        for key in ("remaining", "bills_total", "cashflow", "savings_part", "savings_budget"):
            self.assertEqual(before[key], after[key], key)

    def test_methods_survive_excel_including_overflow(self):
        for month, count in [(1, 1), (2, 33)]:
            for n in range(count):
                for kind in ("bill", "card_sub", "autogiro"):
                    add(self.conn, 2031, month, kind, f"Prov {kind} {n}", kr(50),
                        method="kreditkort" if n % 2 == 0 else "manuell")
            add(self.conn, 2031, month, "card_invoice", "Faktura", kr(170))
        data = xlsx_export.build(self.conn, 2031)
        with db.tx(self.conn):
            xlsx_import.commit(self.conn, xlsx_import.analyze(data, 2032))
        for month in (1, 2):
            before, after = [calc.month_summary(self.conn, y, month)[2] for y in (2031, 2032)]
            for key in ("remaining", "bills_total", "cashflow"):
                self.assertEqual(after[key], before[key], (month, key))
        self.assertFalse(calc.load_month(self.conn, 2032, 3)[0])


class ReviewApiTest(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def post(self, path, status=200, **payload):
        code, result, _ = self.c.req("POST", "/api/" + path, payload)
        self.assertEqual(code, status, result)
        return result

    def copy(self, **kwargs):
        path = "month/2031/2/"
        payload = dict(year=2031, month=1, mode="full", **kwargs)
        preview = self.post(path + "preview", **payload)
        return self.post(path + "apply", revision=preview["revision"], **payload)

    def test_check_survives_undo_attempt(self):
        base_month(self.conn, 2031, 1)
        self.copy()
        tax = db.reserve_id(self.conn, "tax")
        state = self.post(f"accounts/{tax}/check", year=2031, month=2, balance=kr(987))
        before = calc.load_month(self.conn, 2031, 2)
        self.assertIn("avstämt", self.post("month/2031/2/undo", 400, revision=state["undo_copy"]["revision"])["error"])
        self.assertEqual(before, calc.load_month(self.conn, 2031, 2))
        self.assertEqual(calc.account_ledger(self.conn, tax)["balance"], kr(987))
        state = self.post(f"accounts/{tax}/check", year=2031, month=2, balance=None)
        self.assertFalse(self.post("month/2031/2/undo", revision=state["undo_copy"]["revision"])["exists"])
        self.post("month/2031/2")
        self.assertIsNone(calc.account_ledger(self.conn, tax)["balance"])

    def test_fill_empty_requires_choice_and_undo_preserves_edits(self):
        base_month(self.conn, 2031, 1)
        self.post("month/2031/2")
        path = "month/2031/2/"
        args = dict(year=2031, month=1, mode="full")
        plan = self.post(path+"preview", **args)
        self.assertTrue(plan["can_fill"])
        self.assertEqual(plan["fields"], {})
        self.post(path+"apply", 409, revision=plan["revision"], fill_empty=True, **args)
        result = self.copy(fill_empty=True)
        self.assertEqual(result["summary"]["extra"], kr(4500))
        self.assertEqual(result["data"]["gross"], kr(40000))
        self.post(path+"preview", 400, fill_empty=True, **args)
        self.c.req("PATCH", "/api/month/2031/2", {"living_budget": kr(7000)})
        review = self.c.req("GET", "/api/month/2031/2")[1]["undo_copy"]
        result = self.post(path+"undo", revision=review["revision"])
        self.assertTrue(result["exists"])
        self.assertEqual(result["data"]["living_budget"], kr(7000))
        self.assertEqual(result["data"]["gross"], 0)

    def test_booking_a_copied_calculation_needs_updated_consent(self):
        self.post("calcs", type="underhall", name="Test", params={"persons": [{"monthly": 950}]})
        path = "calcs/1/book"
        self.post(path, year=2031, month=1)
        copied = self.copy()
        args = dict(year=2031, month=2)
        old = self.post(path, 409, **args)["existing_rows"]
        iid = copied["items"][0]["id"]
        self.c.req("PATCH", f"/api/items/{iid}", {"paid": True})
        new = self.post(path, 409, confirmed_rows=old, **args)["existing_rows"]
        self.assertNotEqual(old, new)
        self.assertEqual(len(new), 1)
        result = self.post(path, confirmed_rows=new, **args)
        self.assertEqual(result["summary"]["bills_total"], kr(1900))
        self.post(path, 409, confirmed_rows=new, **args)


class ReimportTest(TempDataMixin, unittest.TestCase):
    def test_explicit_and_missing_transport_stay_distinct(self):
        from app import planning
        tr = db.reserve_id(self.conn, "transport")
        for month in (1, 2, 3):
            add(self.conn, 2034, month, "bill", "Bredband", kr(320))
        add(self.conn, 2034, 1, "reserve_alloc", "Transport", kr(690), account_id=tr)
        add(self.conn, 2034, 3, "reserve_alloc", "Transport", 0, account_id=tr)
        p = xlsx_import.analyze(xlsx_export.build(self.conn, 2034), 2035, conn=self.conn)
        with db.tx(self.conn):
            batch, _ = xlsx_import.commit(self.conn, p)
        def proposed(month, **kw):
            return [r["budget"] for r in planning.preview(
                self.conn, (2035, 1), (2035, month), **kw)["rows"] if r["account_id"] == tr]
        self.assertEqual(proposed(2), [kr(690)])
        self.assertEqual(proposed(3), [])
        self.conn.execute("UPDATE import_batches SET summary='{}' WHERE id=?", (batch,))
        self.assertEqual(proposed(2), [])
        iid = next(i["id"] for i in calc.load_month(self.conn, 2035, 1)[1] if i["account_id"] == tr)
        self.assertEqual(proposed(2, mode="select", selected=[iid]), [kr(690)])

    def test_warn_about_older_credit_export(self):
        import io
        import openpyxl
        add(self.conn, 2034, 1, "bill", "Provköp", kr(270), method="kreditkort")
        add(self.conn, 2034, 1, "card_invoice", "Kortfaktura", kr(270))
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_export.build(self.conn, 2034)))
        wb["1"].delete_cols(27, 3)
        buf = io.BytesIO()
        wb.save(buf)
        p = xlsx_import.analyze(buf.getvalue(), 2035)
        self.assertTrue(any(f["type"] == "method_check" and "kreditkort" in f["text"].lower()
                            for f in p["flags"]))

    def test_manual_income_and_tax_are_not_repeated_silently(self):
        import io
        import openpyxl
        from app.xlsx_util import META_COLUMNS, save_with_cache

        add(self.conn, 2034, 1, "other_income", "Barnbidrag", kr(870))
        add(self.conn, 2034, 1, "reserve_payment", "Våravgift", kr(975),
            payment_class="tax", account_id=db.reserve_id(self.conn, "tax"))
        data = xlsx_export.build(self.conn, 2034)
        current = xlsx_import.analyze(data, 2034, conn=self.conn)
        entry = next(r for r in current["merge_plan"][0]["rows"] if r["label"] == "Barnbidrag")
        self.assertEqual(entry["status"], "same")
        # Äldre exporter saknar inkomsttypen. Namnet tolkas då som bidrag och kräver ett beslut.
        wb = openpyxl.load_workbook(io.BytesIO(data))
        wb["1"].delete_cols(openpyxl.utils.column_index_from_string(META_COLUMNS["income_kind"][0]))
        p = xlsx_import.analyze(save_with_cache(wb), 2034, conn=self.conn)
        conflicts = [f for f in p["flags"] if f["type"] == "merge_conflict"]
        self.assertEqual({f["ref"] for f in conflicts}, {"C4", "H14"})
        with self.assertRaises(xlsx_import.ImportFailure), db.tx(self.conn):
            xlsx_import.commit(self.conn, p, strategies={"1": "merge"})
        with db.tx(self.conn):
            xlsx_import.commit(self.conn, p, {f["id"]:"skip" for f in conflicts}, {"1":"merge"})
        self.assertEqual(len(calc.load_month(self.conn, 2034, 1)[1]), 2)
