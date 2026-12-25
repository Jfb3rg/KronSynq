"""Kopiering från en vald månad till nästa kalenderår. Fiktiva data."""
import unittest
from unittest.mock import patch

from app import calc, db, planning
from tests.helpers import ServerMixin, kr
from tests.test_calc import add


class CopyYear(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.src = 2031, 8
        self.year = 2032
        add(self.conn, *self.src, "net_salary", "Lön", kr(26000), actual=kr(26500))
        self.rent = add(self.conn, *self.src, "bill", "Hyra", kr(7200), due_date="2031-08-31",
                        actual=kr(7300), paid=1)
        add(self.conn, *self.src, "bill", "Engång", kr(123), recurring=0)
        add(self.conn, *self.src, "reserve_payment", "Uttag", kr(100), recurring=1)
        self.conn.execute("UPDATE months SET note='Semester',gross=3200000,living_budget=612300")

    def post(self, action, period=None, status=200, **kw):
        y, m = period or self.src
        code, result, _ = self.c.req("POST", f"/api/month/{y}/{m}/copy-year/{action}", kw)
        self.assertEqual(code, status, result)
        return result

    def copy(self, **kw):
        plan = self.post("preview", **kw)
        self.post("apply", revision=plan["revision"], **kw)
        return plan

    def test_calendar_and_schedule(self):
        before = calc.load_month(self.conn, *self.src)
        for cycle, price in (("quarter", 81), ("halfyear", 160), ("year", 315)):
            self.c.req("POST", "/api/subscriptions", dict(name=cycle, amount=kr(price),
                       cycle=cycle, start_date="2031-03-31"))
        plan = self.post("preview")
        self.assertEqual(plan["count"], 12)
        self.assertFalse(calc.load_month(self.conn, self.year, 1)[0])
        self.assertFalse(self.conn.execute("SELECT 1 FROM meta WHERE key LIKE 'copy-%'").fetchone())
        result = self.post("apply", revision=plan["revision"])
        self.assertEqual(result["months"], list(range(1, 13)))
        for m in result["months"]:
            mo, rows, summary = calc.month_summary(self.conn, self.year, m)
            self.assertEqual((mo["note"], mo["gross"], mo["living_budget"]), ("", 3200000, 612300))
            self.assertTrue(all(not r["paid"] and r["actual"] is None for r in rows))
            self.assertEqual(summary["disposable"], plan["months"][m-1]["disposable"])
            self.assertEqual(summary["bills_total"], kr(7200 + (81 if m%3 == 0 else 0)
                             + (160 if m in (3, 9) else 0) + (315 if m == 3 else 0)))
            self.assertFalse(any(i["label"] in ("Uttag", "Engång") for i in rows))
        self.assertEqual(calc.load_month(self.conn, self.year, 2)[1][1]["due_date"], "2032-02-29")
        self.assertEqual(calc.load_month(self.conn, *self.src), before)
        self.assertEqual(self.post("preview")["count"], 0)
        self.post("apply", status=409, revision=plan["revision"])

    def test_keep_existing_skip_excluded_and_undo(self):
        add(self.conn, self.year, 1, "bill", "Sparad", kr(2), paid=1)
        jan = calc.load_month(self.conn, self.year, 1)
        plan = self.copy(excluded=[self.rent])
        self.assertEqual(plan["count"], 11)
        self.assertTrue(plan["months"][0]["exists"])
        self.assertEqual(len(calc.load_month(self.conn, self.year, 2)[1]), 1)
        feb = self.year, 2
        undo = self.post("undo-preview", feb)
        self.conn.execute("UPDATE months SET note='Behåll' WHERE year=2032 AND month=3")
        mid = calc.load_month(self.conn, 2032, 4)[0]["id"]
        self.conn.execute("INSERT INTO meta VALUES(?, 'done')", (f"month-status-{mid}",))
        self.conn.execute("INSERT INTO reserve_checks VALUES(?,2032,5,0)", (db.reserve_id(self.conn, "tax"),))
        self.post("undo", feb, status=409, revision=undo["revision"])
        self.assertTrue(calc.load_month(self.conn, *feb)[0])
        undo = self.post("undo-preview", feb)
        self.assertEqual(undo["months"], [2, *range(6, 13)])
        self.post("undo", feb, revision=undo["revision"])
        self.assertEqual(calc.load_month(self.conn, 2032, 1), jan)
        self.assertEqual([m for m, in self.conn.execute(
            "SELECT month FROM months WHERE year=2032 ORDER BY month")], [1, 3, 4, 5])

    def test_changed_source_target_or_selection(self):
        plan = self.post("preview")
        self.post("apply", status=409, revision=plan["revision"], excluded=[self.rent])
        self.conn.execute("UPDATE items SET budget=budget+17 WHERE id=?", (self.rent,))
        self.post("apply", status=409, revision=plan["revision"])
        plan = self.post("preview")
        db.get_or_create_month(self.conn, 2032, 11)
        self.post("apply", status=409, revision=plan["revision"])
        self.assertEqual(self.post("preview")["count"], 11)
        self.post("preview", (2200, 1), status=400)
        self.post("preview", excluded="ogiltigt", status=400)

    def test_atomic_and_undo_reserved_currency(self):
        self.c.req("POST", "/api/subscriptions", dict(name="Provpris", amount=1000, currency="EUR",
                   cycle="month", start_date="2031-08-07"))
        plan = self.post("preview")
        original = planning.apply

        def stop_in_june(conn, proposed, **kw):
            if proposed["dst"][1] == 6:
                raise ValueError("Avbrutet test")
            return original(conn, proposed, **kw)

        with patch("app.planning.apply", side_effect=stop_in_june):
            self.post("apply", revision=plan["revision"], status=400)
        self.assertFalse(self.conn.execute("SELECT 1 FROM months WHERE year=2032").fetchone())
        self.assertFalse(self.conn.execute("SELECT 1 FROM fx_rates").fetchone())
        self.copy()
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM fx_rates").fetchone()[0], 12)
        jan = self.year, 1
        self.post("undo", jan, revision=self.post("undo-preview", jan)["revision"])
        self.assertFalse(self.conn.execute("SELECT 1 FROM fx_rates").fetchone())

    def test_past_autogiro_warning(self):
        add(self.conn, *self.src, "autogiro", "Test", kr(120))
        with patch("app.calc.iso_today", return_value="2032-02-05"):
            self.assertTrue(any("autogiron" in n for n in self.post("preview")["warnings"]))
