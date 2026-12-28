"""Inkomsttyper genom Excel i 1.0.9. Alla namn och belopp är påhittade."""
import io
import unittest

import openpyxl

from app import calc
from app.xlsx_util import META_COLUMNS
from tests.helpers import kr
from tests.test_excel041 import Base041
from tests.test_excel_review import COL, STOP

SALARY, OTHER, BENEFIT = "net_salary", "other_income", "benefit"
# Namnen pekar ut fel typ, så en gissning räcker inte.
MISLEADING = {"Arbetsplats AB": SALARY, "Stöd A": BENEFIT, "Lön för hobby": OTHER}
AMOUNTS = {"Arbetsplats AB": 30000, "Stöd A": 1200, "Lön för hobby": 800}
TYPE = COL["income_kind"]


def set_type(value, *rows):
    def edit(wb):
        for r in rows:
            wb["1"][f"{TYPE}{r}"] = value
    return edit


def without_type(wb):
    """Som en export från 1.0.8."""
    for name in map(str, range(1, 13)):
        wb[name].delete_cols(openpyxl.utils.column_index_from_string(TYPE))


class IncomeBase(Base041):
    def incomes(self):
        for label, kind in MISLEADING.items():
            self.add(kind, label, kr(AMOUNTS[label]))

    def kinds(self, year=2030):
        return {i["label"]: i["kind"] for i in self.items(year)}

    def reimport(self, data, year=2030, **types):
        p = self.preview(data, year)
        self.commit(p, self.choices(p, year_mismatch="accept", **types))
        return p

    def many(self):
        """14 inkomster på mallens 11 rader. Delposterna har alla tre typerna."""
        for n in range(11):
            self.add(SALARY, f"Extra {n}", kr(100 + n))
        self.incomes()


class RoundTrip(IncomeBase):
    def test_kinds_and_totals_survive(self):
        self.incomes()
        self.add(SALARY, "Arbetsplats AB", kr(31000), month=2, pay_day=25, note="Fiktiv 13:e")
        data = self.export()
        ws = openpyxl.load_workbook(io.BytesIO(data))["1"]
        self.assertEqual(ws[f"{TYPE}1"].value, META_COLUMNS["income_kind"][1])
        self.assertEqual([ws[f"{TYPE}{r}"].value for r in range(4, 8)],
                         [calc.KIND_LABEL[k] for k in MISLEADING.values()] + [None])
        p = self.reimport(data)
        self.assertFalse(self.flags(p, "income_kind"))
        self.assertFalse([u for u in p["unmapped"] if u["ref"].startswith(TYPE)])
        for month in (1, 2):
            self.assertEqual(self.rows(2030, month), self.rows(2025, month))
        self.assertEqual(*(calc.month_summary(self.conn, y, 1)[2]["income_total"] for y in (2025, 2030)))

    def test_every_kind_with_the_same_name(self):
        for n, kind in enumerate(calc.INCOME_KINDS):
            self.add(kind, "Samma namn", kr(100 + n))
        self.reimport(self.export())
        self.assertEqual(self.rows(2030), self.rows())

    def test_replace_keeps_kinds_and_undo_restores(self):
        self.incomes()
        data, before = self.export(), self.state()
        p = self.preview(data)
        batch = self.commit(p, self.choices(p, replace_loss="accept"), "replace")[0]
        self.assertEqual(self.kinds(2025), MISLEADING)
        self.undo(batch)
        self.assertEqual(self.state(), before)


class Overflow(IncomeBase):
    def test_parts_keep_their_kinds(self):
        self.many()
        data = self.export()
        ws = openpyxl.load_workbook(io.BytesIO(data), data_only=True)["1"]
        self.assertEqual((ws["B14"].value, ws[f"{TYPE}14"].value), ("Övrigt (4 poster)", None))
        p = self.reimport(data)
        self.assertFalse(self.flags(p, "merged_row", "income_kind"))
        self.assertEqual(self.rows(2030), self.rows())
        p = self.preview(data)
        self.assertEqual(self.commit(p, self.choices(p), "merge")[1]["items"], 0)

    def test_unknown_or_missing_part_kind_follows_the_name(self):
        self.many()

        def edit(wb):
            ws = wb["1"]
            for r in range(2, 6):
                if ws[f"{COL['part_label']}{r}"].value == "Stöd A":
                    ws[f"{COL['part_kind']}{r}"] = "Påhittad"
                if ws[f"{COL['part_label']}{r}"].value == "Lön för hobby":
                    ws[f"{COL['part_kind']}{r}"] = None
        p = self.preview(self.export(edit=edit), 2030)
        flag, = self.flags(p, "income_kind")
        self.assertEqual(flag["default"], OTHER)
        self.commit(p, self.choices(p, year_mismatch="accept", income_kind=BENEFIT))
        kinds = self.kinds()
        self.assertEqual((kinds["Stöd A"], kinds["Lön för hobby"], kinds["Arbetsplats AB"]), (BENEFIT, SALARY, SALARY))

    def test_changed_total_uses_the_common_kind(self):
        for n in range(13):
            self.add(BENEFIT, f"Stöd {n}", kr(100 + n))

        def edit(wb):
            wb["1"]["C14"] = 999
        p = self.preview(self.export(edit=edit), 2030)
        self.assertEqual(self.flags(p, "merged_row")[0]["default"], STOP)
        self.commit(p, self.choices(p, year_mismatch="accept", merged_row="total"))
        self.assertEqual({(i["kind"], i["budget"]) for i in self.items(2030) if i["label"].startswith("Övrigt")},
                         {(BENEFIT, kr(999))})


class Merge(IncomeBase):
    def test_older_export_with_changed_amount_requires_a_choice(self):
        self.add(SALARY, "Arbetsplats AB", kr(100))
        data = self.export(edit=without_type)
        self.conn.execute("UPDATE items SET budget=?", (kr(120),))
        p = self.preview(data)
        flag, = self.flags(p, "merge_conflict")
        self.assertIn("inkomst med samma namn", flag["text"])
        self.assertEqual(flag["default"], STOP)
        before = self.rows()
        self.commit(p, self.choices(p, merge_conflict="skip"), "merge")
        self.assertEqual(self.rows(), before)

    def test_unchanged_file_adds_nothing(self):
        self.incomes()
        before = self.rows()
        p = self.preview(self.export())
        self.assertEqual({r["status"] for r in p["merge_plan"][0]["rows"]}, {"same"})
        self.assertEqual(self.commit(p, self.choices(p), "merge")[1]["items"], 0)
        self.assertEqual(self.rows(), before)

    def test_missing_rows_are_added_with_the_right_kind(self):
        self.incomes()
        data, before = self.export(), self.rows()
        self.conn.execute("DELETE FROM items WHERE label IN ('Arbetsplats AB','Stöd A')")
        p = self.preview(data)
        self.assertEqual(self.commit(p, self.choices(p), "merge")[1]["items"], 2)
        self.assertEqual(self.rows(), before)

    def test_kind_in_the_app_is_kept_and_shown(self):
        self.incomes()
        data = self.export()
        self.commit(p := self.preview(data), self.choices(p, replace_loss="accept"), "replace")
        self.conn.execute("UPDATE items SET kind=? WHERE label='Arbetsplats AB'", (OTHER,))
        p = self.preview(data)
        row = next(r for r in p["merge_plan"][0]["rows"] if r["label"] == "Arbetsplats AB")
        self.assertEqual(row["status"], "same")
        # Den importerade raden känns igen på cellen och namnet.
        self.assertIn("typen Övrig nettoinkomst i appen behålls (Utbetald lön i filen)", row["reason"])
        self.assertEqual(self.commit(p, self.choices(p), "merge")[1]["items"], 0)
        self.assertEqual(self.kinds(2025)["Arbetsplats AB"], OTHER)


class OtherFiles(IncomeBase):
    GUESSED = {"Arbetsplats AB": OTHER, "Stöd A": OTHER, "Lön för hobby": SALARY}

    def test_older_export_is_read_from_the_name(self):
        self.incomes()
        self.assertFalse(self.flags(self.reimport(self.export(edit=without_type)), "income_kind"))
        self.assertEqual(self.kinds(), self.GUESSED)

    def test_ordinary_workbook_ignores_a_similar_column(self):
        self.commit(p := self.preview(self.loans(**{f"{TYPE}1": "Inkomsttyp", f"{TYPE}4": "Bidrag"})), self.choices(p))
        self.assertEqual(self.kinds(2025), {"Lön": SALARY})

    def test_empty_kind_and_loose_spelling(self):
        self.incomes()

        def edit(wb):
            set_type("  utbetald   LÖN ", 4)(wb)
            set_type(None, 5)(wb)
        self.assertFalse(self.flags(self.reimport(self.export(edit=edit)), "income_kind"))
        self.assertEqual(self.kinds(), {**MISLEADING, "Stöd A": OTHER})

    def test_unknown_kind_is_shown_with_a_choice(self):
        self.incomes()
        # Även typer som hör till utgifter, tal och formeltext ska avvisas.
        for n, value in enumerate(("Påhittad", "Fast räkning", 42, "net_salary")):
            with self.subTest(value=value):
                p = self.preview(self.export(edit=set_type(value, 4)), 2030 + n)
                flag, = self.flags(p, "income_kind")
                self.assertEqual((flag["ref"], flag["default"]), ("C4", OTHER))
                self.assertIn(f"{TYPE}4", flag["text"])
                self.commit(p, self.choices(p, year_mismatch="accept", **({"income_kind": SALARY} if n else {})))
                self.assertEqual(self.kinds(2030 + n), {**MISLEADING, "Arbetsplats AB": SALARY if n else OTHER})

    def test_moved_column_is_found_by_its_title(self):
        self.incomes()

        def edit(wb):
            for name in map(str, range(1, 13)):
                wb[name].insert_cols(openpyxl.utils.column_index_from_string(TYPE), 3)
        self.reimport(self.export(edit=edit))
        self.assertEqual(self.kinds(), MISLEADING)


if __name__ == "__main__":
    unittest.main()
