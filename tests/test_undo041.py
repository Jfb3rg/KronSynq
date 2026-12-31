"""Kopieringsskydd, historik och kontrollerad säkerhetskopia med fiktiva poster."""
from contextlib import closing
import sqlite3
import unittest
from unittest.mock import patch

from app import backup, calc, db, history, planning
from tests.helpers import PASSWORD, ServerMixin, XLSX, kr
from tests.test_calc import add


class SafeUndo(ServerMixin, unittest.TestCase):
    src = (2032, 4)
    dst = (2032, 5)
    path = "/api/month/2032/4"
    may = "/api/month/2032/5"

    def setUp(self):
        super().setUp()
        self.c.setup()
        self.iid = self.bill("Provavgift")

    def bill(self, name):
        return add(self.conn, *self.src, "bill", name, kr(90))

    def api(self, method="GET", path=None, expected=200, **body):
        code, result, _ = self.c.req(method, path or self.path, body or None)
        self.assertEqual(code, expected, result)
        return result

    def copy(self):
        args = dict(year=2032, month=4, mode="full")
        plan = self.api("POST", self.may + "/preview", **args)
        return self.api("POST", self.may + "/apply", revision=plan["revision"], **args)

    def test_schedule_history_across_upgrade(self):
        c = self.conn
        c.execute("INSERT INTO subscriptions(id,name,cycle,start_date) VALUES(7,'Prov','month','2032-02-29')")
        states = [{"rows": [{"subscription_id": 7}], "checks": []}]
        old = dict(c.execute("SELECT * FROM subscriptions WHERE id=7").fetchone())
        # Den äldre versionen saknade båda de valfria kolumnerna.
        old.pop("anchor_day")
        old.pop("payment_group")
        previous = planning.digest([["subscriptions", 7, old]])
        self.assertEqual(history.links(c, states), previous)
        c.execute("UPDATE subscriptions SET anchor_day=31 WHERE id=7")
        self.assertNotEqual(history.links(c, states), previous)
        c.execute("UPDATE subscriptions SET anchor_day=NULL,payment_group='Extrakort' WHERE id=7")
        self.assertNotEqual(history.links(c, states), previous)

    def test_only_reviewed_copy_and_rows_can_be_removed(self):
        first = self.copy()["undo_copy"]
        self.assertTrue(first["delete_month"])
        self.bill("Tillägg")
        second = self.copy()["undo_copy"]
        self.assertEqual([r["label"] for r in second["rows"]], ["Tillägg"])
        self.assertFalse(second["delete_month"])
        self.api("POST", self.may + "/undo", 409)
        self.api("POST", self.may + "/undo", 409, revision=first["revision"])
        self.assertEqual(len(self.api(path=self.may)["items"]), 2)
        result = self.api("POST", self.may + "/undo", revision=second["revision"])
        self.assertEqual([i["label"] for i in result["items"]], ["Provavgift"])

    def test_completed_month_must_be_reopened(self):
        copied = self.copy()
        path = self.may + "/status"
        done = self.api("POST", path, status="done", revision=copied["status_revision"])
        self.assertIn("klar", done["undo_copy"]["blocked"])
        self.api("POST", self.may + "/undo", 409, revision=copied["undo_copy"]["revision"])
        self.api("POST", self.may + "/undo", 400, revision=done["undo_copy"]["revision"])
        with self.assertRaises(ValueError):
            planning.undo(self.conn, self.dst)
        opened = self.api("POST", path, status="started", revision=done["status_revision"])
        result = self.api("POST", self.may + "/undo", revision=opened["undo_copy"]["revision"])
        self.assertFalse(result["exists"])

    def test_new_balance_guards_single_month(self):
        old = self.copy()["undo_copy"]
        did = self.conn.execute("INSERT INTO debts(name) VALUES('Provlån')").lastrowid
        self.conn.execute("INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(?,2032,5,0)", (did,))
        self.api("POST", self.may + "/undo", 409, revision=old["revision"])
        self.assertIn("lånesaldo", self.api(path=self.may)["undo_copy"]["blocked"])

    def undo(self):
        action = self.api()["last_change"]
        self.assertIsNotNone(action)
        return self.api("POST", self.path + "/undo-change", token=action["token"], password=PASSWORD)

    def test_history_rebases_after_reuse_and_preserves_other_month(self):
        other = self.bill("Andra")
        self.api()
        a, b = [f"/api/items/{i}" for i in (self.iid, other)]
        self.api("PATCH", a, budget=kr(91))
        self.api("PATCH", b, budget=kr(92))
        self.api("DELETE", b)
        self.api("DELETE", a)
        add(self.conn, *self.dst, "bill", "Orörd", kr(123))
        untouched = history.snapshot(self.conn, self.dst)
        for expected in ([91], [91, 92], [91, 90], [90, 90]):
            result = self.undo()
            self.assertEqual({r["label"]: r["budget"] for r in result["items"]},
                             dict(zip(["Provavgift", "Andra"], map(kr, expected))))
        self.assertIsNone(self.api()["last_change"])
        self.assertEqual(history.snapshot(self.conn, self.dst), untouched)

    def test_month_and_row_reuse_after_clear(self):
        self.api()
        edited = self.api("PATCH", f"/api/items/{self.iid}", budget=kr(105))
        self.api("DELETE", revision=edited["clear"]["revision"], password=PASSWORD)
        add(self.conn, *self.dst, "bill", "Orörd", kr(77))
        self.undo()
        self.assertEqual(self.undo()["items"][0]["budget"], kr(90))
        self.assertEqual(calc.load_month(self.conn, *self.dst)[1][0]["budget"], kr(77))

    def test_previous_conflict_still_blocks_after_reuse(self):
        aid = db.reserve_id(self.conn, "tax")
        iid = add(self.conn, *self.src, "reserve_alloc", "Prov", kr(50), account_id=aid)
        self.api()
        path = f"/api/items/{iid}"
        self.api("PATCH", path, budget=kr(52))
        self.conn.execute("UPDATE accounts SET name='Ändrat namn' WHERE id=?", (aid,))
        self.api("DELETE", path)
        add(self.conn, *self.dst, "bill", "Ny", kr(100))
        self.undo()
        action = self.api()["last_change"]
        self.api("POST", self.path + "/undo-change", 409, token=action["token"])

    def test_replace_needs_valid_backup_and_current_status(self):
        with open(XLSX, "rb") as file:
            data = file.read()
        def preview():
            code, p, _ = self.c.req("POST", "/api/import/preview?year=2032&filename=test.xlsx", raw=data)
            self.assertEqual(code, 200, p)
            return p["token"]
        path = "/api/import/commit"
        args = dict(token=preview(), strategies={"4": "replace"})
        reviewed = self.api()
        self.api("POST", self.path + "/status", status="done", revision=reviewed["status_revision"])
        self.api("POST", path, 409, **args)
        args["token"] = preview()
        before = history.snapshot(self.conn, self.src)
        self.api("POST", path, 400, **args)
        self.assertFalse(backup.list_backups())
        args["decisions"] = {"replace_loss:4:A1": "accept"}
        with patch("app.backup.validate_file", return_value="fel"):
            self.api("POST", path, 500, **args)
        self.assertEqual(history.snapshot(self.conn, self.src), before)
        files = backup.list_backups()
        self.assertEqual(len(files), 1)
        with closing(sqlite3.connect(backup.backup_path(files[0]["name"]))) as c:
            self.assertEqual(c.execute("SELECT label FROM items").fetchone()[0], "Provavgift")

    def test_existing_duplicate_schedules_do_not_create_more_charges(self):
        for name in ("Prov Film", "prov  film"):
            sid = self.conn.execute("INSERT INTO subscriptions(name,cycle,start_date) VALUES(?,'month','2032-04-02')",
                                    (name,)).lastrowid
            self.conn.execute("INSERT INTO sub_prices(sub_id,valid_from,amount) VALUES(?,'2032-04-02',?)", (sid, kr(25)))
        plan = planning.preview(self.conn, self.src, self.dst)
        self.assertEqual(len([r for r in plan["rows"] if r.get("subscription_id")]), 1)
        self.assertIn("överlappande", " ".join(plan["notes"]))
        row = planning.forecast(self.conn, 2032)[4]
        self.assertEqual(row["bills"], kr(115))
        self.assertTrue(row["schedule_warnings"])
        result = self.api("POST", self.path + "/sync-subs")["result"]
        self.assertEqual(result["added"], 1)
        self.assertTrue(result["warnings"])
        self.assertEqual(self.api("POST", self.path + "/sync-subs")["result"]["added"], 0)

    def test_no_implicit_tax_account(self):
        for kind in ("reserve_alloc", "reserve_payment"):
            self.api("POST", "/api/items", 400, year=2032, month=4, kind=kind, budget=kr(70))
        self.assertEqual(len(self.api()["items"]), 1)
