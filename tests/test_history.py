"""Ångra i en isolerad databas med enbart fiktiva uppgifter."""
import json
import unittest

from app import calc, db, history, planning
from tests.helpers import PASSWORD, ServerMixin, kr
from tests.test_calc import add


class History(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.period = (2032, 4)
        self.url = "/api/month/2032/4"

    def request(self, method="GET", url=None, status=200, **body):
        headers = {}
        if url and url.endswith("/forward-preview"):
            headers["If-Match"] = self.c.item_versions[url.removesuffix("/forward-preview")]
        code, result, _ = self.c.req(method, url or self.url, body or None, headers=headers)
        self.assertEqual(code, status, result)
        return result

    def undo(self, change=None, status=200, password=None):
        change = change or self.request()["last_change"]
        return self.request("POST", self.url+"/undo-change", status, token=change["token"], password=password)

    def clear(self, remove=True):
        self.request("DELETE" if remove else "POST", self.url if remove else self.url+"/reset",
                     password=PASSWORD, revision=self.request()["clear"]["revision"])
        return self.request()["last_change"]

    def bill(self, month=4, **kwargs):
        return add(self.conn, 2032, month, "bill", "Avgift", kr(73), series_key="avg", **kwargs)

    def forward(self, inline=False):
        row = self.request()["items"][0]
        path = "/api/items/"+str(row["id"])
        data = {"budget": kr(83)}
        if inline:
            self.request("PATCH", path, **data)
            data["previous_budget"] = row["budget"]
        plan = self.request("POST", path+"/forward-preview", **data)
        return self.request("PATCH", path, forward_revision=plan["revision"], **data)["last_change"]

    def test_multiple_changes_stale_token_and_limit(self):
        iid = self.bill()
        self.request()
        for n in range(12):
            self.request("PATCH", f"/api/items/{iid}", budget=kr(100+n))
        self.assertEqual(len(history.stack(self.conn, self.period)), 10)
        latest = self.request()["last_change"]
        self.assertEqual(self.undo(latest)["items"][0]["budget"], kr(110))
        self.undo(latest, 409)
        for n in reversed(range(1, 10)):
            self.assertEqual(self.undo()["items"][0]["budget"], kr(100+n))
        self.assertIsNone(self.request()["last_change"])

    def test_ordinary_row_month_status_and_delete(self):
        self.bill()
        original = history.snapshot(self.conn, self.period)
        self.assertEqual(self.c.req("POST", self.url+"/status", {"status": "done",
                         "revision": self.request()["status_revision"]})[0], 200)
        d = self.request("PATCH", note="Kontroll", gross=kr(83))
        self.assertEqual(d["month_states"][3], "started")
        added = self.request("POST", "/api/items", year=2032, month=4, label="Ny", budget=kr(2))
        path = f"/api/items/{added['item_id']}"
        self.request("PATCH", path, paid=True, actual=0)
        self.request("DELETE", path)
        self.assertEqual(self.undo()["items"][-1]["actual"], 0)
        self.assertIsNone(self.undo()["items"][-1]["actual"])
        self.assertEqual(len(self.undo()["items"]), 1)
        self.assertEqual(self.undo()["month_states"][3], "done")
        self.undo()
        self.assertEqual(history.snapshot(self.conn, self.period), original)

    def test_forward_conflict_is_atomic(self):
        self.bill()
        later = self.bill(5)
        self.bill(6)
        action = self.forward()
        self.conn.execute("UPDATE items SET actual=0 WHERE id=?", (later,))
        self.undo(action, 409)
        self.assertEqual([calc.load_month(self.conn, 2032, m)[1][0]["budget"] for m in (4, 5, 6)], [kr(83)]*3)
        self.assertEqual(calc.load_month(self.conn, 2032, 5)[1][0]["actual"], 0)

    def test_inline_undo_restores_original_and_status(self):
        self.bill()
        self.bill(5)
        self.bill(6, paid=1)
        self.conn.execute("INSERT INTO meta SELECT 'month-status-'||id,'done' FROM months WHERE month=4")
        before = [history.snapshot(self.conn, (2032, m)) for m in (4, 5, 6)]
        action = self.forward(inline=True)
        self.assertEqual(action["periods"], [[2032, 4], [2032, 5]])
        self.assertEqual(action["budget"], [kr(83), kr(73)])
        self.assertIsNone(self.undo(action)["last_change"])
        self.assertEqual(before, [history.snapshot(self.conn, (2032, m)) for m in (4, 5, 6)])

    def test_prices_including_later_edit(self):
        sub = self.request("POST", "/api/subscriptions", name="Prov", cycle="month", start_date="2032-03-08",
                           amount=kr(61), currency="SEK")["subscriptions"][0]
        for m in (3, 4, 5):
            calc.sync_subscriptions(self.conn, 2032, m)
        sid = sub["id"]
        original = history.prices(self.conn, sid)
        self.undo(self.forward())
        self.assertEqual(history.prices(self.conn, sid), original)
        self.assertEqual(calc.load_month(self.conn, 2032, 5)[1][0]["budget"], kr(61))
        action = self.forward()
        self.conn.execute("UPDATE sub_prices SET amount=? WHERE sub_id=?", (kr(21), sid))
        self.undo(action, 409)
        self.assertEqual(history.prices(self.conn, sid)[-1]["amount"], kr(21))

    def test_clears_restore_only_this_month_across_restart(self):
        self.bill(paid=1, actual=0)
        self.bill(5)
        mid = self.request()["data"]["id"]
        self.conn.execute("INSERT INTO reserve_checks VALUES(?,2032,4,?)", (db.reserve_id(self.conn,"tax"), kr(230)))
        self.conn.execute("INSERT INTO meta VALUES(?,'done')", (f"month-status-{mid}",))
        self.conn.execute("INSERT INTO meta VALUES(?,?)", (planning.undo_key(self.period), json.dumps({"rows":[]})))
        original = history.snapshot(self.conn, self.period)
        for remove in (False, True):
            action = self.clear(remove)
            db.init_db()
            self.assertEqual(self.request()["last_change"], action)
            self.undo(action, 403, "fel")
            self.conn.execute("UPDATE items SET actual=actual IS NULL WHERE month_id<>?", (mid,))
            other = history.snapshot(self.conn, (2032, 5))
            self.undo(action, password=PASSWORD)
            self.assertEqual(original, history.snapshot(self.conn, self.period))
            self.assertEqual(other, history.snapshot(self.conn, (2032, 5)))
            self.undo(action, 409, PASSWORD)

    def test_reused_identifiers_and_new_budget(self):
        self.bill()
        action = self.clear()
        self.bill(5)
        other = history.snapshot(self.conn, (2032, 5))
        self.undo(action, password=PASSWORD)
        self.assertEqual(other, history.snapshot(self.conn, (2032, 5)))
        self.assertEqual(self.request()["items"][0]["budget"], kr(73))
        action = self.clear()
        self.bill(actual=kr(69))
        self.undo(action, 409, PASSWORD)
        self.assertEqual(self.request()["items"][0]["actual"], kr(69))

    def test_deleted_account_blocks_relinking(self):
        aid = db.reserve_id(self.conn, "tax")
        add(self.conn, 2032, 4, "reserve_alloc", "Prov", kr(72), account_id=aid)
        action = self.clear()
        self.conn.execute("DELETE FROM accounts WHERE id=?", (aid,))
        self.undo(action, 409, PASSWORD)
        self.assertFalse(self.request()["exists"])

    def test_later_subscription_charge_protects_price(self):
        self.request("POST", "/api/subscriptions", name="Prov", cycle="month", start_date="2032-04-08",
                     amount=kr(73), currency="SEK")
        calc.sync_subscriptions(self.conn, 2032, 4)
        action = self.forward()
        calc.sync_subscriptions(self.conn, 2032, 5)
        self.undo(action, 409)
        self.assertEqual(calc.load_month(self.conn, 2032, 5)[1][0]["budget"], kr(83))

    def test_inline_after_other_edit_lists_only_later_months(self):
        iid = self.bill()
        self.bill(5)
        self.request()
        path = f"/api/items/{iid}"
        data = {"budget": kr(83), "previous_budget": kr(73)}
        self.request("PATCH", path, budget=kr(83))
        self.request("PATCH", note="Ny notering")
        plan = self.request("POST", path+"/forward-preview", **data)
        action = self.request("PATCH", path, forward_revision=plan["revision"], **data)["last_change"]
        self.assertEqual(action["periods"], [[2032, 5]])
        result = self.undo(action)
        self.assertEqual(result["data"]["note"], "Ny notering")
        self.assertEqual(result["items"][0]["budget"], kr(83))
        self.assertEqual(calc.load_month(self.conn, 2032, 5)[1][0]["budget"], kr(73))

    def test_automatic_payment_requires_new_review(self):
        from unittest.mock import patch
        iid = self.bill(method="autogiro", due_date="2032-04-22")
        self.request()
        with patch("app.calc.iso_today", return_value="2032-04-21"):
            action = self.request("PATCH", f"/api/items/{iid}", budget=kr(91))["last_change"]
        with patch("app.calc.iso_today", return_value="2032-04-22"):
            self.undo(action, 409)
            reviewed = self.request()["last_change"]
            self.assertEqual(reviewed["passed"], ["2032-04-22"])
            self.assertEqual(self.undo(reviewed)["items"][0]["budget"], kr(73))

    def test_automatic_payment_after_copy_is_preserved(self):
        from unittest.mock import patch
        self.bill(method="autogiro", due_date="2032-04-22")
        with patch("app.calc.iso_today", return_value="2032-05-21"):
            calc.copy_month(self.conn, (2032, 4), (2032, 5))
        with patch("app.calc.iso_today", return_value="2032-05-22"):
            planning.undo(self.conn, (2032, 5))
        self.assertEqual(calc.load_month(self.conn, 2032, 5)[1][0]["budget"], kr(73))

    def test_import_undo_rejects_replaced_account(self):
        from app import xlsx_import
        from tests.test_import import load
        aid = self.conn.execute("INSERT INTO accounts(name,kind) VALUES('Första','savings')").lastrowid
        add(self.conn, 2025, 1, "savings_transfer", "Test", kr(73), account_id=aid)
        preview = xlsx_import.analyze(load(), 2025, None, "fiktiv.xlsx", self.conn)
        with db.tx(self.conn):
            batch, _ = xlsx_import.commit(self.conn, preview, decisions={"replace_links:1:A1": "accept"},
                                          strategies={"1": "replace"})
        self.conn.execute("DELETE FROM accounts WHERE id=?", (aid,))
        self.request("POST", f"/api/imports/{batch}/undo", 409)
        self.conn.execute("INSERT INTO accounts(id,name,kind) VALUES(?,'Annat','savings')", (aid,))
        self.request("POST", f"/api/imports/{batch}/undo", 409)
        self.assertFalse(self.conn.execute("SELECT id FROM items WHERE account_id=?", (aid,)).fetchone())
