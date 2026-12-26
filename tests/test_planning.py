import io
import unittest

import openpyxl

from app import calc, db, planning, xlsx_import, xlsx_export
from tests.helpers import ServerMixin, XLSX, PASSWORD


class PlanningTest(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def post(self, path, **body):
        status, data, _ = self.c.req("POST", "/api/" + path, body)
        self.assertEqual(status, 200, data)
        return data

    def test_preview_copy_undo(self):
        for label in ("Hyra", "El"):
            self.post(
                "items",
                year=2027,
                month=12,
                kind="bill",
                label=label,
                budget=9100,
                actual=9000,
                paid=True,
                due_date="2027-12-31",
            )
        self.post(
            "items", year=2027, month=12, kind="bill", label="Extra", recurring=False
        )
        self.post("items", year=2027, month=12, kind="card_invoice", label="Kort")
        before = calc.load_month(self.conn, 2027, 12)
        for month, day in [(1, 31), (2, 29), (3, 31)]:
            path = f"month/2028/{month}/"
            src = dict(
                year=2028 if month > 1 else 2027, month=month - 1 or 12, mode="full"
            )
            plan = self.post(path + "preview", **src)
            self.assertFalse(calc.load_month(self.conn, 2028, month)[0])
            self.assertEqual(len(plan["rows"]), 2)
            result = self.post(path + "apply", revision=plan["revision"], **src)
            self.assertEqual(result["items"][0]["due_date"], f"2028-{month:02}-{day}")
            self.assertTrue(
                all(not i["paid"] and i["actual"] is None for i in result["items"])
            )
            self.assertEqual(self.post(path + "preview", **src)["rows"], [])
            self.assertEqual(
                self.c.req(
                    "POST",
                    "/api/" + path + "apply",
                    dict(src, revision=plan["revision"]),
                )[0],
                409,
            )
        self.c.req(
            "PATCH", "/api/items/" + str(result["items"][0]["id"]), {"budget": 111}
        )
        self.post("items", year=2028, month=3, label="Ny")
        review = self.c.req("GET", "/api/" + path.rstrip("/"))[1]["undo_copy"]
        undo = self.post(path + "undo", revision=review["revision"])
        self.assertEqual([i["label"] for i in undo["items"]], ["Hyra", "Ny"])
        self.assertEqual(before, calc.load_month(self.conn, 2027, 12))
        args = dict(year=2027, month=12)
        self.assertEqual(
            len(self.post(path + "preview", mode="full", once=True, **args)["choices"]),
            3,
        )
        self.assertEqual(
            len(
                self.post(
                    path + "preview",
                    mode="select",
                    selected=[before[1][1]["id"]],
                    **args,
                )["rows"]
            ),
            1,
        )

    def test_real_and_forecast(self):
        self.conn.execute("UPDATE accounts SET opening=0")
        self.post(
            "items", year=2027, month=1, kind="net_salary", budget=50000, actual=45000
        )
        self.post("items", year=2027, month=1, kind="bill", budget=10000)
        self.post(
            "items", year=2027, month=1, kind="reserve_payment", budget=2000, paid=True,
            account_id=db.reserve_id(self.conn, "tax"),
        )
        self.post(
            "subscriptions",
            name="År",
            cycle="year",
            start_date="2027-02-28",
            amount=12000,
        )
        changes = self.conn.total_changes
        rows = planning.forecast(self.conn, 2027)
        self.assertEqual(self.conn.total_changes, changes)
        self.assertEqual([r["cash"] for r in rows[:3]], [33000, 28000, 40000])
        self.assertEqual(rows[0]["actual"], 43000)
        self.assertEqual(rows[0]["remaining"], -10000)
        # Betalning från separat reserv belastar inte lönekontot.
        payroll = calc.account_ledger(self.conn, 1)
        self.assertEqual(payroll["actual_balance"], 45000)
        self.assertEqual(payroll["balance"], 35000)  # Planen tar även med obetald räkning.
        self.assertEqual(calc.account_ledger(self.conn, db.reserve_id(self.conn,"tax"))["balance"],-2000)
        self.assertEqual(calc.year_summary(self.conn, 2027)["tax_actual"], 2000)
        self.assertEqual(self.post("month/2027/2/preview", mode="empty")["rows"], [])
        self.assertEqual(
            self.conn.execute("SELECT count(*) FROM months").fetchone()[0], 1
        )
        self.assertNotIn(
            PASSWORD, self.conn.execute("SELECT pw_hash FROM users").fetchone()[0]
        )

    def test_changed_excel_cell(self):
        with open(XLSX, "rb") as f:
            p = xlsx_import.analyze(f.read(), 2025)
        with db.tx(self.conn):
            batch, _ = xlsx_import.commit(self.conn, p)
        book = openpyxl.load_workbook(io.BytesIO(xlsx_export.build(self.conn, 2025)))
        book["1"]["H2"] = 4321.12
        buf = io.BytesIO()
        book.save(buf)
        with db.tx(self.conn):
            xlsx_import.commit(self.conn, xlsx_import.analyze(buf.getvalue(), 2030))
        self.assertTrue(
            any(i["budget"] == 432112 for i in calc.load_month(self.conn, 2030, 1)[1])
        )
        self.c.req("PATCH", "/api/month/2025/1", {"note": "Senare"})
        with self.assertRaises(xlsx_import.ImportFailure), db.tx(self.conn):
            xlsx_import.undo(self.conn, batch)

    def test_import_must_match_preview(self):
        with open(XLSX, "rb") as f:
            status, result, _ = self.c.req(
                "POST", "/api/import/preview?year=2025", raw=f.read()
            )
        self.assertEqual(status, 200)
        self.post("items", year=2025, month=1, label="Sen ändring")
        st, _, _ = self.c.req(
            "POST",
            "/api/import/commit",
            {"token": result["token"], "strategies": {"1": "replace"}},
        )
        self.assertEqual(st, 409)
        self.assertEqual(
            [i["label"] for i in calc.load_month(self.conn, 2025, 1)[1]],
            ["Sen ändring"],
        )

    def test_paid_recurring_credit_and_contract(self):
        self.post(
            "items",
            year=2027,
            month=1,
            label="Gym",
            kind="bill",
            method="kreditkort",
            paid=True,
            recurring=True,
            budget=12900,
        )
        self.assertEqual(
            len(planning.preview(self.conn, (2027, 1), (2027, 2))["rows"]), 1
        )
        self.assertEqual(planning.forecast(self.conn, 2027)[1]["bills"], 12900)
        self.post(
            "subscriptions",
            name="Gym",
            cycle="month",
            start_date="2027-01-03",
            amount=12900,
        )
        self.assertEqual(
            len(planning.preview(self.conn, (2027, 1), (2027, 2))["rows"]), 1
        )
        self.assertEqual(calc.sync_subscriptions(self.conn, 2027, 1), 0)
        self.assertEqual(
            [r["bills"] for r in planning.forecast(self.conn, 2027)], [12900] * 12
        )

    def test_new_rate_after_fallback(self):
        self.post(
            "subscriptions",
            name="Valuta",
            cycle="month",
            start_date="2027-01-03",
            amount=1000,
            currency="EUR",
        )
        self.post("month/2027/1")
        self.conn.execute(
            "UPDATE settings SET value='12500000' WHERE key='fx_fallback_EUR'"
        )
        self.assertEqual(self.post("month/2027/2")["items"][0]["budget"], 12500)
        self.post("fx", currency="EUR", date="2027-01-01", rate_micro=11000000)
        self.assertEqual(self.post("month/2027/3")["items"][0]["budget"], 11000)
        self.assertEqual(calc.load_month(self.conn, 2027, 1)[1][0]["budget"], 11500)

    def test_replace_conflict_rollback(self):
        self.post("items", year=2025, month=1, label="Original")
        with open(XLSX, "rb") as f:
            p = xlsx_import.analyze(f.read(), 2025)
        with db.tx(self.conn):
            batch, _ = xlsx_import.commit(self.conn, p, strategies={"1": "replace"})
        self.conn.execute("UPDATE items SET paid=1 WHERE import_batch=?", (batch,))
        before = list(self.conn.iterdump())
        with self.assertRaises(xlsx_import.ImportFailure), db.tx(self.conn):
            xlsx_import.undo(self.conn, batch)
        self.assertEqual(before, list(self.conn.iterdump()))
