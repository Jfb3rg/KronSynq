"""API-prov: första inloggning, sessionsskydd, obehörig åtkomst, import via HTTP, backup och återställning."""
import os
import sqlite3
import unittest
from unittest.mock import patch
import urllib.parse

from tests.helpers import Client, PASSWORD, ServerMixin, XLSX, kr


def _read(p):
    with open(p, "rb") as f:
        return f.read()


class AuthTest(ServerMixin, unittest.TestCase):
    def test_first_setup_no_default_password(self):
        s, d, _ = self.c.req("GET", "/api/state")
        self.assertTrue(d["needs_setup"])
        s, d, _ = self.c.req("POST", "/api/login", {"username": "admin", "password": "admin"})
        self.assertEqual(s, 401)
        s, d, _ = self.c.req("POST", "/api/setup", {"username": "testare", "password": "kort"})
        self.assertEqual(s, 400)
        self.c.setup()
        other = Client(self.base)
        s, d, _ = other.req("POST", "/api/setup", {"username": "annan", "password": "ettannatlosen99"})
        self.assertEqual(s, 409)
        hashed = self.conn.execute("SELECT pw_hash FROM users").fetchone()[0]
        self.assertTrue(hashed.startswith("scrypt$"))
        self.assertNotIn(PASSWORD, hashed)

    def test_unauthorized_rejected(self):
        self.c.setup()
        anon = Client(self.base)
        for method, path in (("GET", "/api/month/2025/1"), ("GET", "/api/backups"), ("GET", "/api/export/2025.xlsx"),
                             ("POST", "/api/items"), ("GET", "/api/backups/kronsynq-20250101-000000.sqlite")):
            s, d, _ = anon.req(method, path, {} if method == "POST" else None)
            self.assertEqual(s, 401, path)
        # inloggad men utan CSRF-token
        s, d, _ = self.c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "bill", "budget": 100}, csrf=False)
        self.assertEqual(s, 403)
        # fel ursprung
        s, d, _ = self.c.req("POST", "/api/items", {"year": 2025, "month": 1}, headers={"Origin": "http://evil.example"})
        self.assertEqual(s, 403)
        # felaktigt lösenord ger 401 och utloggning tar bort sessionen
        s, _ = anon.login(pw="fel-losenord-123")
        self.assertEqual(s, 401)
        self.c.req("POST", "/api/logout")
        s, _, _ = self.c.req("GET", "/api/month/2025/1")
        self.assertEqual(s, 401)

    def test_security_headers_and_cookie(self):
        s, d, h = self.c.req("POST", "/api/setup", {"username": "testare", "password": PASSWORD})
        cookie = h.get("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        s, body, h = self.c.req("GET", "/")
        self.assertIn("default-src 'self'", h["Content-Security-Policy"])
        self.assertEqual(h["X-Frame-Options"], "DENY")

    def test_login_throttle(self):
        self.c.setup()
        anon = Client(self.base)
        codes = [anon.login(pw="fel-losenord-xx")[0] for _ in range(7)]
        self.assertIn(429, codes)


class ApiFlowTest(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def test_month_flow_and_validation(self):
        c = self.c
        s, d, _ = c.req("PATCH", "/api/month/2025/1", {"gross": kr(40000), "living_budget": kr(10000)})
        self.assertEqual(s, 200)
        for kind, amt in (("net_salary", 30000), ("other_income", 2000), ("bill", 12000), ("card_sub", 600),
                          ("autogiro", 2400)):
            s, d, _ = c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": kind, "label": kind, "budget": kr(amt)})
            self.assertEqual(s, 200, d)
        acc = {a["purpose"]: a["id"] for a in d["accounts"] if a["kind"] == "reserve"}
        c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "reserve_alloc", "label": "Transport",
                                     "budget": kr(2000), "account_id": acc["transport"]})
        s, d, _ = c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "reserve_alloc", "label": "Skatt",
                                               "budget": kr(500), "account_id": acc["tax"]})
        self.assertEqual(d["summary"]["disposable"], kr(14500))
        self.assertEqual(d["summary"]["extra"], kr(4500))
        # bocka av och redigera
        iid = d["items"][2]["id"]
        s, d, _ = c.req("PATCH", f"/api/items/{iid}", {"paid": True, "actual": kr(12100)})
        self.assertEqual(d["summary"]["remaining"], kr(600))
        self.assertEqual(d["summary"]["auto_total"], kr(2400))
        # negativ levnadsbudget avvisas, negativ post (återbetalning) tillåts
        s, d, _ = c.req("PATCH", "/api/month/2025/1", {"living_budget": -100})
        self.assertEqual(s, 400)
        s, d, _ = c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "bill", "label": "Återbetalning",
                                               "budget": kr(-50000)})
        self.assertEqual(s, 200)
        s, d, _ = c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "hack", "budget": 1})
        self.assertEqual(s, 400)
        s, d, _ = c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "bill", "budget": 10.5})
        self.assertEqual(s, 400)
        # kopiera till nästa månad
        s, d, _ = c.req("POST", "/api/month/2025/2", {"copy_from": {"year": 2025, "month": 1}})
        self.assertEqual(s, 200)
        self.assertTrue(all(not i["paid"] and i["actual"] is None for i in d["items"]))

    def test_debt_payment_via_api(self):
        c = self.c
        s, d, _ = c.req("POST", "/api/debts", {"name": "Billån", "opening": kr(20000), "opening_year": 2025,
                                               "opening_month": 1})
        did = d["debts"][0]["id"]
        s, d, _ = c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "debt_payment", "label": "Billån",
                                               "debt_id": did, "amort": kr(800), "interest": kr(200)})
        self.assertEqual(d["summary"]["bills_total"], kr(1000))
        s, d, _ = c.req("GET", "/api/accounts")
        self.assertEqual(d["debts"][0]["balance"], kr(19200))

    def test_subscription_price_change_history(self):
        c = self.c
        s, d, _ = c.req("POST", "/api/subscriptions", {"name": "Streaming", "cycle": "month", "start_date": "2025-01-05",
                                                       "amount": kr(129), "currency": "SEK"})
        sid = d["subscriptions"][0]["id"]
        s, d, _ = c.req("POST", "/api/month/2025/1", {})
        self.assertEqual(d["summary"]["bills"]["subs"], kr(129))
        c.req("POST", f"/api/subscriptions/{sid}/prices", {"valid_from": "2025-02-01", "amount": kr(149)})
        s, d, _ = c.req("GET", "/api/month/2025/1")
        self.assertEqual(d["summary"]["bills"]["subs"], kr(129))  # historik oförändrad
        s, d, _ = c.req("POST", "/api/month/2025/2", {"copy_from": {"year": 2025, "month": 1}})
        self.assertEqual(d["summary"]["bills"]["subs"], kr(149))
        s, d, _ = c.req("POST", "/api/subscriptions", {"name": "Årsavgift", "cycle": "year", "start_date": "2025-03-01",
                                                       "amount": kr(1200)})
        a = next(x for x in d["subscriptions"] if x["name"] == "Årsavgift")
        self.assertEqual(a["monthly_comparable"], kr(100))
        s, d, _ = c.req("GET", "/api/subscriptions/calendar?from=2025-01-01&months=12")
        self.assertEqual(len([e for e in d["events"] if e["name"] == "Årsavgift" and e["type"] == "charge"]), 1)
        # låst kurs går inte att ändra
        c.req("POST", "/api/subscriptions", {"name": "Moln", "cycle": "month", "start_date": "2025-01-20",
                                             "amount": 1000, "currency": "EUR"})
        c.req("POST", "/api/month/2025/1/sync-subs", {})
        s, d, _ = c.req("GET", "/api/fx")
        locked = [r for r in d["rates"] if r["locked"]]
        self.assertTrue(locked)
        s, d, _ = c.req("DELETE", f"/api/fx/{locked[0]['id']}")
        self.assertEqual(s, 409)

    def test_seasonal_contract(self):
        def create(**fields):
            return self.c.req("POST", "/api/subscriptions",
                              dict(name="Provfilm", cycle="month", currency="SEK", **fields))
        status, first, _ = create(start_date="2031-01-03", amount=kr(70))
        self.assertEqual(status, 200)
        sid = first["subscriptions"][0]["id"]
        path = f"/api/subscriptions/{sid}"
        stop = dict(cancelled_on="2031-02-15")
        self.assertEqual(self.c.req("PATCH", path, stop)[0], 400)
        self.assertEqual(self.c.req("PATCH", path, dict(**stop, end_date="2031-02-28"))[0], 200)
        self.assertEqual(create(start_date="2031-02-28", amount=kr(80), restart_of=sid)[0], 409)
        self.assertEqual(create(start_date="2031-08-03", amount=kr(80), restart_of=sid)[0], 200)
        self.assertEqual(create(start_date="2031-09-03", amount=kr(90), restart_of=sid)[0], 409)
        for m, amount in enumerate([70,70,0,0,0,0,0,80,80], 1):
            month = self.c.req("POST", f"/api/month/2031/{m}",
                               {"copy_from": {"year":2031,"month":m-1}} if m>1 else {})[1]
            self.assertEqual(month["summary"]["bills"]["subs"], kr(amount))
            listing = self.c.req("GET", f"/api/subscriptions?year=2031&month={m}")[1]
            self.assertEqual(listing["monthly_comparable_total"], kr(amount))
        cells = listing["history"][0]["months"]
        self.assertEqual(cells[2:7], [None]*5)
        self.assertEqual([cells[i]["plan"] for i in [0,1,7]], [kr(70),kr(70),kr(80)])
        calendar = self.c.req("GET","/api/subscriptions/calendar?from=2031-01-01&months=12")[1]
        self.assertEqual([int(e["date"][5:7]) for e in calendar["events"] if e["type"]=="charge"],
                         [1,2,8,9,10,11,12])

    def test_notify_preview_is_dry_run(self):
        self.c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "bill", "label": "Hyra",
                                          "budget": kr(8000), "due_date": "2025-01-28"})
        s, d, _ = self.c.req("GET", "/api/notify/preview?today=2025-01-26")
        self.assertTrue(d["dry_run"])
        self.assertIn("Hyra", d["home_assistant"]["json"]["message"])
        self.assertNotIn("token", str(d).lower().replace("bot••••••", ""))

    def test_auto_fx_disabled_by_default(self):
        s, d, _ = self.c.req("POST", "/api/fx/auto", {})
        self.assertEqual(s, 400)
        from app import server
        server.AUTO_FX_FETCHER = lambda url: {"date": "2025-01-02", "rates": {"EUR": 11.25}}
        try:
            self.c.req("PATCH", "/api/settings", {"_before": self.c.req("GET", "/api/settings")[1]["settings"], "fx_auto_enabled": True, "fx_auto_url": "https://kurser.invalid/x"})
            s, d, _ = self.c.req("POST", "/api/fx/auto", {})
            self.assertEqual(s, 200, d)
            self.assertEqual(d["rates"][0]["rate_micro"], 11250000)
        finally:
            server.AUTO_FX_FETCHER = None

    def _upload(self, data, year=2025, name="fiktiv-ekonomi.xlsx"):
        q = urllib.parse.urlencode({"year": year, "filename": name})
        return self.c.req("POST", f"/api/import/preview?{q}", raw=data)

    @patch("app.calc.iso_today", return_value="2026-03-15")
    def test_import_twice_broken_export_reimport(self, _today):
        with open(XLSX, "rb") as f:
            data = f.read()
        s, p, _ = self._upload(data)
        self.assertEqual(s, 200, p)
        self.assertFalse(p["duplicate_file"])
        s, r, _ = self.c.req("POST", "/api/import/commit", {"token": p["token"], "decisions": {}})
        self.assertEqual(s, 200, r)
        s, p2, _ = self._upload(data)
        self.assertTrue(p2["duplicate_file"])
        s, r2, _ = self.c.req("POST", "/api/import/commit", {"token": p2["token"]})
        self.assertEqual(s, 409)
        s, bad, _ = self._upload(b"trasig fil")
        self.assertEqual(s, 400)
        self.assertIn("XLSX", bad["error"])
        s, bad, _ = self.c.req("POST", "/api/import/commit", {"token": p2["token"], "decisions": {"x": "y"}})
        self.assertEqual(s, 400)
        s, xl, h = self.c.req("GET", "/api/export/2025.xlsx")
        self.assertEqual(s, 200)
        self.assertTrue(xl[:2] == b"PK")
        s, p3, _ = self._upload(xl, 2031, "export.xlsx")
        self.assertEqual(s, 200)
        s, r3, _ = self.c.req("POST", "/api/import/commit", {"token": p3["token"]})
        self.assertEqual(s, 400)
        self.assertIn("2025", r3["error"])
        year_flag, = [f for f in p3["flags"] if f["type"] == "year_mismatch"]
        s, r3, _ = self.c.req("POST", "/api/import/commit",
                               {"token": p3["token"], "decisions": {year_flag["id"]: "accept"}})
        self.assertEqual(s, 200, r3)
        a = self.c.req("GET", "/api/year/2025")[1]["totals"]
        b = self.c.req("GET", "/api/year/2031")[1]["totals"]
        # Excel kopierar planen. Framtida autogiro har ännu inte räknats som sparat.
        self.assertEqual(a.pop("savings_actual"), kr(24000))
        self.assertEqual(b.pop("savings_actual"), 0)
        self.assertEqual(a, b)
        s, lst, _ = self.c.req("GET", "/api/imports")
        self.assertEqual(len(lst["imports"]), 2)
        s, lst, _ = self.c.req("POST", f"/api/imports/{r['batch']}/undo", {})
        self.assertEqual(self.c.req("GET", "/api/year/2025")[1]["totals"]["income_total"], 0)

    def test_backup_and_restore(self):
        c = self.c
        c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "net_salary", "label": "Lön", "budget": kr(30000)})
        s, b, _ = c.req("POST", "/api/backups", {})
        self.assertEqual(s, 200)
        name = b["name"]
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "backups", name)))
        c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "bill", "label": "Efter backup", "budget": kr(5)})
        s, d, _ = c.req("POST", f"/api/backups/{name}/restore", {"password": "fel-losenord-1"})
        self.assertEqual(s, 403)
        revision = next(e["revision"] for e in b["backups"] if e["name"] == name)
        pre = c.req("POST", f"/api/backups/{name}/preview", {"revision": revision})[1]
        s, d, _ = c.req("POST", f"/api/backups/{name}/restore",
                        {"password": PASSWORD, "revision": revision, "token": pre["token"]})
        self.assertEqual(s, 200, d)
        self.assertTrue(d["pre_restore_backup"])
        s, _, _ = c.req("GET", "/api/month/2025/1")
        self.assertEqual(s, 401)   # måste logga in igen
        c.login()
        s, d, _ = c.req("GET", "/api/month/2025/1")
        self.assertEqual([i["label"] for i in d["items"]], ["Lön"])
        # ladda ned och återställ via uppladdning
        s, raw, _ = c.req("GET", f"/api/backups/{name}")
        self.assertEqual(raw[:15], b"SQLite format 3")
        preview = c.req("POST", "/api/restore-preview", raw=raw)[1]
        s, d, _ = c.req("POST", "/api/restore-upload", raw=raw,
                        headers={"X-Confirm-Password": PASSWORD, "X-KronSynq-Preview": preview["token"]})
        self.assertEqual(s, 200, d)
        c.login()
        s, d, _ = c.req("POST", "/api/restore-upload", raw=b"inte en databas", headers={"X-Confirm-Password": PASSWORD})
        self.assertEqual(s, 400)
        # främmande sqlite avvisas
        p = os.path.join(self.tmp, "fel.sqlite")
        x = sqlite3.connect(p)
        x.execute("CREATE TABLE t(a)")
        x.commit()
        x.close()
        s, d, _ = c.req("POST", "/api/restore-upload", raw=_read(p), headers={"X-Confirm-Password": PASSWORD})
        self.assertEqual(s, 400)
        s, d, _ = c.req("GET", "/api/backups/..%2F..%2Fetc%2Fpasswd")
        self.assertIn(s, (401, 404))


if __name__ == "__main__":
    unittest.main()
