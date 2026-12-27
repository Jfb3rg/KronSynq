"""Månadsstatus är ett manuellt val, fristående från betalningar och import."""
import unittest

from app import calc
from tests.helpers import PASSWORD, ServerMixin, kr


class MonthStatusTest(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.path = "month/2031/12"

    def request(self, method="GET", path=None, expected=200, **body):
        status, data, _ = self.c.req(method, "/api/" + (path or self.path), body or None)
        self.assertEqual(status, expected, data)
        return data

    def choose(self, data, status, expected=200):
        return self.request("POST", self.path + "/status", expected, status=status,
                            revision=data["status_revision"])

    def test_only_user_can_complete(self):
        missing = self.request()
        self.assertEqual(missing["month_states"], ["new"] * 12)
        self.choose(missing, "done", 404)
        self.assertFalse(self.request()["exists"])
        empty = self.request("POST")
        self.assertEqual(empty["month_states"][-1], "new")
        d = self.request("POST", "items", year=2031, month=12, kind="bill", label="El", budget=kr(400))
        self.assertEqual(d["month_states"][-1], "started")
        d = self.request("PATCH", "items/" + str(d["item_id"]), paid=True)
        self.assertEqual(d["summary"]["remaining"], 0)
        self.assertEqual(d["month_states"][-1], "started")
        before = calc.load_month(self.conn, 2031, 12)
        complete = self.choose(d, "done")
        self.assertEqual(complete["month_states"][-1], "done")
        self.assertEqual(self.request(path="month/2031/1")["month_states"][-1], "done")
        self.assertEqual(self.request(path="month/2032/1")["month_states"][-1], "new")
        self.assertEqual(self.choose(complete, "started")["month_states"][-1], "started")
        self.assertEqual(calc.load_month(self.conn, 2031, 12), before)

    def test_stale_status_and_invalid_input(self):
        before = self.request("PATCH", gross=kr(32000))
        self.choose(before, "green", 400)
        prepared = self.choose(before, "new")
        self.assertEqual(prepared["month_states"][-1], "new")
        self.choose(before, "done", 409)
        changed = self.request("PATCH", gross=kr(33000))
        self.assertEqual(changed["month_states"][-1], "started")
        self.choose(prepared, "done", 409)
        self.choose(changed, "done")
        self.assertEqual(self.request("PATCH", living_budget=kr(9000))["month_states"][-1], "started")

    def test_copy_and_delete_do_not_transfer_status(self):
        d = self.request("POST", "items", year=2031, month=12, kind="card_sub", label="Prov", budget=kr(100))
        self.choose(d, "done")
        target = self.request("POST", "month/2032/1", copy_from=dict(year=2031, month=12))
        self.assertEqual(target["month_states"][0], "started")
        self.assertEqual(target["summary"]["bills"]["subs"], kr(100))
        self.assertEqual(self.request()["month_states"][-1], "done")
        self.request("DELETE", password=PASSWORD, revision=self.request()["clear"]["revision"])
        self.assertEqual(self.request("POST")["month_states"][-1], "new")

    def test_agreements_and_monthly_subscriptions_share_rows(self):
        self.request("POST", "items", year=2031, month=12, kind="card_sub", label="Prov", budget=kr(110), actual=kr(105))
        for name, kind in (("Prov", "card_sub"), ("Annan", "autogiro")):
            self.request("POST", "subscriptions", name=name, kind=kind, start_date="2031-12-05", cycle="month", amount=kr(150))
        for count in (1, 0):
            d = self.request("POST", self.path + "/sync-subs")
            self.assertEqual(d["result"]["added"], count)
            self.assertEqual(d["summary"]["bills"]["subs"], kr(105))
            self.assertEqual(d["summary"]["bills_total"], kr(255))
            self.assertEqual(len(d["items"]), 2)

    def test_change_then_revert_does_not_restore_done(self):
        d = self.request("POST", "items", year=2031, month=12, kind="bill", label="El", budget=kr(400))
        path = "items/" + str(d["item_id"])
        self.choose(d, "done")
        self.request("PATCH", path, paid=True)
        self.assertEqual(self.request("PATCH", path, paid=False)["month_states"][-1], "started")
        self.choose(self.request(), "done")
        self.request("POST", "items", year=2031, month=11, kind="bill", label="Värme", budget=kr(200))
        src = dict(year=2031, month=11, mode="full")
        plan = self.request("POST", self.path + "/preview", **src)
        self.assertEqual(self.request()["month_states"][-1], "done")
        self.request("POST", self.path + "/apply", 400, revision=plan["revision"], **src)
        self.assertEqual(self.request()["month_states"][-1], "done")
        self.choose(self.request(), "started")
        plan = self.request("POST", self.path + "/preview", **src)
        d = self.request("POST", self.path + "/apply", revision=plan["revision"], **src)
        self.assertEqual(d["month_states"][-1], "started")
        self.assertEqual(self.request("POST", self.path + "/undo", revision=d["undo_copy"]["revision"])["month_states"][-1], "started")

    def test_removing_contract_keeps_monthly_amount_and_status(self):
        d = self.request("POST", "subscriptions", name="Musik", kind="card_sub",
                         start_date="2031-12-05", cycle="month", amount=kr(150))
        month = self.request("POST", self.path + "/sync-subs")
        self.choose(month, "done")
        self.request("DELETE", "subscriptions/" + str(d["subscriptions"][0]["id"]))
        month = self.request()
        self.assertEqual(month["month_states"][-1], "done")
        self.assertEqual(month["summary"]["bills"]["subs"], kr(150))
