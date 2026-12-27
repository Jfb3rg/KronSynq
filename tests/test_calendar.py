"""Kontroller av kalenderår med helt fiktiva poster."""
import unittest
from types import SimpleNamespace

from app import calc, db, server
from tests.helpers import TempDataMixin, kr
from tests.test_calc import add


class Calendar(TempDataMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.tax = db.reserve_id(self.conn, "tax")
        self.req = SimpleNamespace(conn=self.conn, query={"year": "2032"})
        self.conn.execute("UPDATE accounts SET opening=?,opening_year=2032,opening_month=9 WHERE id=?",
                          (kr(900), self.tax))
        for month in (1, 9, 12):
            add(self.conn, 2032, month, "reserve_alloc", "Överföring", kr(400), paid=1, account_id=self.tax)
        add(self.conn, 2032, 9, "reserve_payment", "Skatt", kr(750), account_id=self.tax)

    def account(self):
        return next(a for a in server.accounts(self.req)["accounts"] if a["id"] == self.tax)

    def read_version(self, account_id):
        row = next(a for a in server.accounts(self.req)["accounts"] if a["id"] == account_id)
        self.req.headers = {"If-Match": f'"{row["revision"]}"'}

    def overview(self, m):
        data = server.month_payload(self.conn, 2032, m)
        return next(a["overview"] for a in data["accounts"] if a["id"] == self.tax)

    def test_calendar_never_looks_forward(self):
        before = self.account()
        summary = calc.year_summary(self.conn, 2032)
        december = self.overview(12)
        add(self.conn, 2033, 1, "reserve_alloc", "Ny", kr(700), paid=1, account_id=self.tax)
        add(self.conn, 2033, 1, "reserve_payment", "Plan", kr(600), account_id=self.tax)
        self.assertEqual(self.account(), before)
        self.assertEqual(summary, calc.year_summary(self.conn, 2032))
        self.assertEqual(december, self.overview(12))
        self.assertEqual(december["plan"], before["ledger"])
        self.assertEqual([(r["year"],r["month"]) for r in before["ledger"]],
                         [(2032, m) for m in range(1,13)])
        self.req.query["year"] = "2033"
        january = self.account()["ledger"][0]
        self.assertEqual(january["actual_opening"], kr(1700))
        self.assertEqual(january["opening"], kr(950))
        self.assertEqual(january["actual_closing"], kr(2400))
        self.assertEqual(january["actual_net"], kr(700))
        self.assertEqual(january["planned_net"], kr(100))

    def test_unknown_opening_does_not_hide_payments_or_invent_savings(self):
        january = self.overview(1)["current"]
        self.assertEqual(january["added"], kr(400))
        self.assertIsNone(january["actual_closing"])
        rows = self.account()["ledger"]
        self.assertEqual(rows[8]["actual_net"], kr(400))
        self.assertEqual(rows[8]["planned_net"], -kr(350))
        self.assertFalse(rows[8]["items"][-1]["booked"])
        self.assertEqual(rows[9]["added"], 0)
        self.assertFalse(rows[9]["exists"])
        self.assertEqual(rows[9]["closing"], rows[8]["closing"])
        self.assertEqual(rows[11]["actual_closing"], kr(1700))

    def test_check_before_start_is_visible_and_later_opening_still_wins(self):
        self.req.json = lambda: dict(year=2032, month=1, balance=kr(320))
        server.check_balance(self.req, self.tax)
        rows = self.account()["ledger"]
        self.assertEqual(rows[0]["check"], kr(320))
        self.assertEqual(rows[7]["actual_closing"], kr(320))
        self.assertEqual(rows[8]["actual_opening"], kr(900))
        self.assertEqual(rows[8]["actual_closing"], kr(1300))

    def test_confirmed_payment_once_and_explicit_zero(self):
        self.conn.execute("UPDATE items SET actual=?,paid=1 WHERE kind='reserve_payment'", (kr(80),))
        r = self.overview(9)["current"]
        self.assertEqual((r["actual_out"], r["actual_net"]), (kr(80), kr(320)))
        self.conn.execute("UPDATE items SET actual=0 WHERE kind='reserve_payment'")
        self.assertEqual(self.overview(9)["current"]["actual_net"], kr(400))

    def test_future_transport_and_archive_do_not_erase_history(self):
        y = calc.year_summary(self.conn, 2032)
        add(self.conn, 2033, 1, "reserve_payment", "Service", kr(600),
            account_id=db.reserve_id(self.conn, "transport"))
        self.req.query["year"] = "2033"
        self.read_version(self.tax)
        server.delete_account(self.req, self.tax)
        self.assertEqual(y, calc.year_summary(self.conn, 2032))
        self.assertNotIn(self.tax, [a["id"] for a in server.accounts(self.req)["accounts"]])
        self.req.query["year"] = "2032"
        self.assertEqual(self.account()["actual_balance"], kr(1700))

    def test_opening_requires_date_and_cannot_move(self):
        for fn, body in [(server.add_account, dict(name="Prov", kind="reserve", opening=0)),
                         (server.add_debt, dict(name="Lån", opening=kr(500), opening_year=2032))]:
            self.req.json = lambda: body
            with self.assertRaises(server.ApiError):
                fn(self.req)
        self.req.json = lambda: dict(opening=kr(100), opening_year=2033, opening_month=1)
        self.read_version(self.tax)
        with self.assertRaises(server.ApiError):
            server.patch_account(self.req, self.tax)
        self.assertEqual(self.account()["actual_balance"], kr(1700))

    def test_debt_savings_and_goal_scope(self):
        did = self.conn.execute("INSERT INTO debts(name,opening,opening_year,opening_month) "
                                "VALUES('Båt',200000,2032,8)").lastrowid
        aid = self.conn.execute("INSERT INTO accounts(name,kind,opening,opening_year,opening_month) "
                                "VALUES('Båt','savings',50000,2032,8)").lastrowid
        before = server.accounts(self.req)
        add(self.conn, 2033, 2, "debt_payment", "Lån", kr(100), amort=kr(100), interest=0, paid=1, debt_id=did)
        add(self.conn, 2033, 2, "savings_transfer", "Båt", kr(50), actual=kr(90), account_id=aid)
        self.assertEqual(before, server.accounts(self.req))

    def test_existing_undated_balance_keeps_original_boundary_after_upgrade(self):
        self.conn.execute("UPDATE accounts SET opening_year=NULL, opening_month=NULL WHERE id=?", (self.tax,))
        did = self.conn.execute("INSERT INTO debts(name,opening) VALUES('Båt',200000)").lastrowid
        old = self.account()["actual_balance"]
        db.init_db()
        add(self.conn, 2031, 7, "reserve_alloc", "Tidigare", kr(100), paid=1, account_id=self.tax)
        add(self.conn, 2031, 7, "debt_payment", "Tidigare", kr(100), amort=kr(100), paid=1, debt_id=did)
        db.init_db()
        self.assertEqual(self.account()["actual_balance"], old)
        self.assertEqual(calc.debt_ledger(self.conn, did)["actual_balance"], kr(2000))
        self.assertIsNone(self.account()["opening_year"])

    def test_existing_buffer_never_becomes_payroll(self):
        buffer = self.conn.execute("INSERT INTO accounts(name,kind,opening,opening_year,opening_month) "
                                   "VALUES('Buffert','bank',20000,2032,1)").lastrowid
        add(self.conn, 2032, 12, "net_salary", "Prov", kr(500), paid=1)
        self.req.query["year"] = "2033"
        self.read_version(1)
        server.delete_account(self.req, 1)
        add(self.conn, 2033, 1, "net_salary", "Prov", kr(700), paid=1)
        self.assertEqual(calc.account_ledger(self.conn, buffer, (2033, 1))["actual_balance"], kr(200))
        new = self.conn.execute("INSERT INTO accounts(name,kind,opening,opening_year,opening_month) "
                                "VALUES('Ersättare','bank',10000,2033,1)").lastrowid
        self.assertEqual(calc.account_ledger(self.conn, new, (2033, 1))["actual_balance"], kr(800))
        self.assertEqual(calc.account_ledger(self.conn, buffer, (2033, 1))["actual_balance"], kr(200))

    def test_archive_payroll_preserves_old_year_with_or_without_replacement(self):
        self.conn.execute("UPDATE accounts SET opening=?,opening_year=2032,opening_month=12 WHERE id=1", (kr(300),))
        add(self.conn, 2032, 12, "net_salary", "Prov", kr(500), paid=1)
        old = calc.account_ledger(self.conn, 1, (2032,12))["actual_balance"]
        self.assertEqual(old, kr(400))  # 300 + 500 i lön − 400 till separat reserv.
        self.req.query["year"] = "2033"
        self.read_version(1)
        server.delete_account(self.req, 1)
        self.assertEqual(calc.account_ledger(self.conn, 1, (2032,12))["actual_balance"], old)
        new = self.conn.execute("INSERT INTO accounts(name,kind,opening,opening_year,opening_month) "
                                "VALUES('Ny','bank',20000,2033,1)").lastrowid
        add(self.conn, 2033, 1, "net_salary", "Prov", kr(700), paid=1)
        self.assertEqual(calc.account_ledger(self.conn, 1, (2032,12))["actual_balance"], old)
        self.assertEqual(calc.account_ledger(self.conn, new)["actual_balance"], kr(900))

    def test_archive_with_items_keeps_detail_and_previous_check(self):
        from app import planning
        self.req.query["year"] = "2033"
        add(self.conn, 2033, 1, "reserve_payment", "Prov", kr(300), account_id=self.tax, paid=1)
        self.read_version(self.tax)
        server.delete_account(self.req, self.tax)
        self.assertTrue(self.account()["archived"])
        self.assertEqual(self.account()["ledger"][0]["actual_out"], kr(300))
        self.req.json = lambda: dict(year=2032,month=12,balance=kr(400))
        server.check_balance(self.req, self.tax)
        self.assertEqual(self.account()["actual_balance"], kr(100))
        plan = planning.preview(self.conn, (2032, 12), (2033, 2))
        self.assertFalse(plan["rows"])
        self.assertTrue(any("arkiverad" in x for x in plan["notes"]))
