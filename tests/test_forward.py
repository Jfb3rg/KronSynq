"""Ändring framåt och rensning med fiktiva ekonomiposter."""
import unittest
from unittest.mock import patch

from app import backup, calc, db
from tests.helpers import PASSWORD, ServerMixin, kr
from tests.test_calc import add


class MonthChanges(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.url = "/api/month/2031/4"

    def request(self, method, url, status=200, **body):
        headers = {}
        if url.endswith("/forward-preview"):
            headers["If-Match"] = self.c.item_versions[url.removesuffix("/forward-preview")]
        code, result, _ = self.c.req(method, url, body or None, headers=headers)
        self.assertEqual(code, status, result)
        return result

    def bill(self, month, year=2031, value=54, **fields):
        return add(self.conn, year, month, "bill", "Testavgift", kr(value), series_key="avg", **fields)

    def amounts(self):
        return dict(self.conn.execute("SELECT id,budget FROM items"))

    def test_change_only_matching_unpaid_rows(self):
        self.bill(3)
        source = self.bill(4)
        later = self.bill(5)
        self.bill(6, paid=1)
        self.bill(7, actual=0)
        self.bill(8, value=56)
        self.bill(9, recurring=0)
        self.bill(10)
        self.bill(10)
        self.bill(11)
        self.conn.execute("INSERT INTO meta SELECT 'month-status-'||id,'done' FROM months WHERE month=11")
        self.bill(12)
        self.conn.execute("INSERT INTO reserve_checks VALUES(?,2031,12,0)", (db.reserve_id(self.conn, "tax"),))
        january = self.bill(1, year=2032)
        add(self.conn, 2031, 5, "bill", "Testavgift", kr(54))
        expected = self.amounts()
        self.request("GET", self.url)
        path = f"/api/items/{source}"
        proposal = self.request("POST", path+"/forward-preview", budget=kr(61))
        self.assertEqual(proposal["changed"], 2)
        self.assertEqual(expected, self.amounts())
        self.request("PATCH", path, budget=kr(61), forward_revision=proposal["revision"])
        for iid in [source, later, january]:
            expected[iid] = kr(61)
        self.assertEqual(expected, self.amounts())

    def test_stale_preview_and_cancel(self):
        path = f"/api/items/{self.bill(4)}"
        future = self.bill(5)
        self.request("GET", self.url)
        proposal = self.request("POST", path+"/forward-preview", budget=kr(61))
        self.conn.execute("UPDATE items SET paid=1 WHERE id=?", (future,))
        self.request("PATCH", path, 409, budget=kr(61), forward_revision=proposal["revision"])
        self.assertEqual(set(self.amounts().values()), {kr(54)})
        self.request("PATCH", path, budget=kr(61))
        self.assertEqual(self.amounts()[future], kr(54))

    def test_inactive_and_automatic(self):
        iid = add(self.conn, 2031, 4, "card_sub", "Test", 0)
        self.request("GET", self.url)
        self.request("POST", f"/api/items/{iid}/forward-preview", 400, budget=kr(61))
        path = f"/api/items/{self.bill(4)}"
        self.bill(5, method="autogiro")
        self.request("GET", self.url)
        with patch("app.calc.iso_today", return_value="2031-05-19"):
            proposal = self.request("POST", path+"/forward-preview", budget=kr(61))
        self.assertEqual(proposal["changed"], 0)

    def test_yearly_price_preserves_past_and_next_price(self):
        data = self.request("POST", "/api/subscriptions", name="Årsavgift", cycle="year",
                            start_date="2030-04-04", amount=kr(85), currency="SEK")
        sid = data["subscriptions"][0]["id"]
        self.conn.execute("INSERT INTO sub_prices(sub_id,valid_from,amount,currency) VALUES(?,?,?,'SEK')",
                          (sid, "2033-04-01", kr(85)))
        for y in range(2030, 2034):
            self.assertEqual(calc.sync_subscriptions(self.conn, y, 4), 1)
        row = self.request("GET", self.url)["items"][0]
        path = f"/api/items/{row['id']}"
        proposal = self.request("POST", path+"/forward-preview", budget=kr(90))
        self.assertEqual(proposal["changed"], 1)
        self.request("PATCH", path, budget=kr(90), forward_revision=proposal["revision"])
        self.assertEqual([calc.load_month(self.conn, y, 4)[1][0]["budget"] for y in range(2030, 2034)],
                         list(map(kr, [85, 90, 90, 85])))
        prices = self.conn.execute("SELECT amount FROM sub_prices ORDER BY valid_from")
        self.assertEqual([p[0] for p in prices], list(map(kr, [85, 90, 85])))

    def test_clear_requires_recent_data_password_and_backup(self):
        self.bill(4, paid=1)
        revision = self.request("GET", self.url)["clear"]["revision"]
        self.request("DELETE", self.url, 403, password="fel", revision=revision)
        self.conn.execute("INSERT INTO reserve_checks VALUES(?,2031,4,0)", (db.reserve_id(self.conn, "tax"),))
        self.request("DELETE", self.url, 409, password=PASSWORD, revision=revision)
        revision = self.request("GET", self.url)["clear"]["revision"]
        with patch("app.backup.create_backup", side_effect=OSError):
            self.request("POST", self.url+"/reset", 500, password=PASSWORD, revision=revision)
        self.assertEqual(self.request("GET", self.url)["items"][0]["paid"], 1)
        self.assertEqual(backup.list_backups(), [])

    def test_reset_and_delete_are_limited_to_one_month(self):
        iid = self.bill(4, paid=1, actual=kr(59), method="autogiro", due_date="2031-04-08")
        other = self.bill(5, paid=1)
        self.conn.execute("UPDATE months SET note='Test' WHERE month=4")
        self.conn.execute("INSERT INTO reserve_checks VALUES(?,2031,4,0)", (db.reserve_id(self.conn, "tax"),))
        self.conn.execute("INSERT INTO meta SELECT 'month-status-'||id,'done' FROM months WHERE month=4")
        revision = self.request("GET", self.url)["clear"]["revision"]
        result = self.request("POST", self.url+"/reset", password=PASSWORD, revision=revision)
        saved = db.connect(backup.backup_path(result["backup"]))
        try:
            self.assertEqual(calc.load_month(saved, 2031, 4)[1][0]["actual"], kr(59))
        finally:
            saved.close()
        with patch("app.calc.iso_today", return_value="2031-04-09"):
            reset = self.request("GET", self.url)
        item = reset["items"][0]
        self.assertEqual((item["id"], item["budget"], item["paid"], item["actual"]), (iid, kr(54), 0, None))
        self.assertEqual(item["debit_status"], "automatic")
        self.assertEqual(reset["data"]["note"], "Test")
        self.assertEqual(reset["month_states"][3], "started")
        self.assertEqual(reset["clear"]["checks"], 1)
        self.request("DELETE", self.url, password=PASSWORD, revision=reset["clear"]["revision"])
        self.assertFalse(self.request("GET", self.url)["exists"])
        self.assertEqual(self.amounts(), {other: kr(54)})
        self.assertEqual(calc.load_month(self.conn, 2031, 5)[1][0]["paid"], 1)
        self.assertFalse(self.conn.execute("SELECT 1 FROM reserve_checks").fetchone())
        self.assertEqual(len(backup.list_backups()), 2)
