"""Isolerade kontroller av granskning, återställning och samtidig redigering."""
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from unittest.mock import Mock
import unittest
from unittest.mock import patch

from app import backup, db, server
from tests.helpers import Client, PASSWORD, ServerMixin


class Protection(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def call(self, method, path, body=None, *, status=200, client=None, **kw):
        code, result, _ = (client or self.c).req(method, "/api/" + path, body, **kw)
        self.assertEqual(code, status, result if code != status else "")
        return result

    def second(self, path):
        other = Client(self.base)
        self.assertEqual(other.login()[0], 200)
        for client in (self.c, other):
            self.call("GET", path, client=client)
        return other

    def test_account_changed_or_deleted_in_other_tab(self):
        rows = self.call("POST", "accounts", dict(name="Prov", kind="savings"))["accounts"]
        path = "accounts/" + str(next(r["id"] for r in rows if r["name"] == "Prov"))
        old = self.second("accounts")
        self.call("PATCH", path, dict(name="Nytt"))
        self.call("PATCH", path, dict(name="Gammalt"), client=old, status=409)
        self.call("DELETE", path, client=old, status=409)
        self.call("DELETE", path)
        self.call("PATCH", path, dict(name="Borta"), client=old, status=404)

    def test_balance_zero_unread_and_different_month(self):
        did = self.call("POST", "debts", dict(name="Testlån"))["debts"][0]["id"]
        path = f"debts/{did}/balances"
        old = self.second("accounts")
        body = dict(year=2031, month=12, before=None, balance=0)
        self.call("POST", path, body)
        self.call("POST", path, dict(body, balance=700), status=409, client=old)
        self.call("POST", path, dict(body, balance=None), status=409, client=old)
        self.call("POST", path, dict(body, year=2032, month=1, balance=200), client=old)
        self.assertEqual([tuple(r) for r in self.conn.execute(
            "SELECT year,balance FROM debt_balances ORDER BY year")], [(2031, 0), (2032, 200)])
        self.call("POST", path, dict(body, before=0, balance=50))
        self.call("PATCH", f"debts/{did}", dict(name="Ändrat"))
        self.call("DELETE", f"debts/{did}", status=409, client=old)

    def test_calculation_changed_same_total(self):
        body = dict(type="fri", name="Prov", params={"rows": [{"amount": "123"}]})
        cid = self.call("POST", "calcs", body)["calcs"][0]["id"]
        old = self.second("calcs")
        path = f"calcs/{cid}"
        self.call("PATCH", path, dict(body, name="Ny"))
        self.call("POST", path + "/book", dict(year=2031, month=1), client=old, status=409)
        self.call("DELETE", path, client=old, status=409)
        self.call("PATCH", path, body, client=old, status=409)
        self.call("DELETE", path)
        self.call("PATCH", path, body, client=old, status=404)
        self.assertFalse(self.conn.execute("SELECT id FROM months").fetchall())

    def test_settings_independent_keys_and_atomic_conflict(self):
        before = self.call("GET", "settings")["settings"]
        self.call("PATCH", "settings", dict(weeks_per_month=5, _before=before))
        self.call("PATCH", "settings", dict(notify_days_before=6, _before=before))
        self.call("PATCH", "settings", dict(fx_input_enabled=False, weeks_per_month=6, _before=before), status=409)
        current = self.call("GET", "settings")["settings"]
        self.assertEqual(current, dict(before, weeks_per_month="5", notify_days_before="6"))

    def example(self, later=True):
        for y, m in ((2031, 12), (2032, 1)):
            self.call("POST", "items", dict(year=y, month=m, kind="bill", label="Testpost", budget=2345))
        copy = self.call("POST", "backups", {})["backups"][0]
        if later:
            self.call("POST", "items", dict(year=2032, month=2, kind="bill", label="Senare", budget=999))
        return copy, "backups/" + copy["name"]

    def test_preview_cancel_and_changed_copy(self):
        copy, path = self.example()
        body = {"revision": copy["revision"]}
        before = backup.list_backups()
        info = self.call("POST", path + "/preview", body)
        self.assertEqual(info["current"]["months"], 3)
        self.assertEqual(info["copy"], dict(accounts=self.conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0],
                                            debts=0, transfers=0, months=2, first=2031, last=2032, items=2))
        self.assertNotIn("Testpost", json.dumps(info))
        self.assertEqual(before, backup.list_backups())
        self.call("POST", path + "/restore", dict(password=PASSWORD), status=409)
        self.call("POST", path + "/restore", dict(body, password=PASSWORD), status=400)
        target = Path(backup.backup_path(copy["name"]))
        target.write_bytes(Path(backup.backup_path(backup.create_backup("annan"))).read_bytes())
        self.call("POST", path + "/restore", dict(body, password=PASSWORD, token=info["token"]), status=400)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM months").fetchone()[0], 3)
        self.assertEqual(len(backup.list_backups()), 2)

    def test_upload_token_cannot_confirm_different_contents(self):
        copy, _ = self.example()
        raw = Path(backup.backup_path(copy["name"])).read_bytes()
        info = self.call("POST", "restore-preview", raw=raw)
        other = Path(backup.backup_path(backup.create_backup("annan"))).read_bytes()
        headers = {"X-KronSynq-Preview": info["token"], "X-Confirm-Password": PASSWORD}
        self.call("POST", "restore-upload", raw=other, headers=headers, status=400)
        self.assertEqual(len(backup.list_backups()), 2)
        self.call("POST", "restore-upload", raw=raw, headers=headers)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM months").fetchone()[0], 2)

    def test_fresh_installation_restores_history_settings_and_login(self):
        copy, path = self.example(later=False)
        original = {k: self.call("GET", k) for k in ("year/2031", "year/2032", "month/2031/12", "month/2032/1")}
        old_dir = backup.backup_dir()
        with tempfile.TemporaryDirectory() as fresh, patch.dict(os.environ, DATA_DIR=fresh, BACKUP_DIR=old_dir):
            db.init_db()
            self.c = Client(self.base)
            self.c.setup(user="tillfallig", pw="Lösenord-i-prov-123")
            self.call("PATCH", "settings", dict(weeks_per_month=6, _before={"weeks_per_month": "4"}))
            body = dict(revision=copy["revision"])
            info = self.call("POST", path + "/preview?source=external", body)
            self.assertEqual(info["current"]["months"], 0)
            self.call("POST", path + "/restore?source=external",
                      dict(body, password="Lösenord-i-prov-123", token=info["token"]))
            self.call("GET", "settings", status=401)
            self.assertEqual(self.c.login(user="tillfallig", pw="Lösenord-i-prov-123")[0], 401)
            self.assertEqual(self.c.login()[0], 200)
            self.assertEqual(self.call("GET", "settings")["settings"]["weeks_per_month"], "4")
            for key, value in original.items():
                self.assertEqual(self.call("GET", key), value)

    def test_health_is_independent_of_backup_and_checks_tables(self):
        with patch.dict(os.environ, BACKUP_DIR=db.db_path()):
            self.assertEqual(self.call("GET", "health"), {"ok": True})
        tables = [r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            with self.subTest(table=table):
                self.conn.execute(f"ALTER TABLE {table} RENAME TO temp_missing")
                try:
                    self.assertFalse(server.health())
                finally:
                    self.conn.execute(f"ALTER TABLE temp_missing RENAME TO {table}")

    def test_health_does_not_create_or_expose_data(self):
        with tempfile.TemporaryDirectory() as empty, patch.dict(os.environ, DATA_DIR=empty):
            self.call("GET", "health", status=503)
            self.assertEqual(list(Path(empty).iterdir()), [])
            Path(db.db_path()).write_text("privat prov")
            self.assertEqual(self.call("GET", "health", status=503), {"ok": False, "error": "Databasen kan inte läsas."})

    def test_inflight_writes_cannot_enter_restored_database(self):
        for path, data in [("items", dict(year=2035, month=4, kind="bill", label="Köad", budget=10)),
                           ("password", dict(current=PASSWORD, new="Annat-lösenord-987"))]:
            with self.subTest(path=path):
                copy = backup.backup_path(backup.create_backup())
                queued = threading.Event()
                original = server.request_tx

                def blocked(req):
                    queued.set()
                    return original(req)

                with ThreadPoolExecutor(1) as pool, patch.object(server, "request_tx", blocked):
                    with db.WRITE_LOCK:
                        response = pool.submit(self.c.req, "POST", "/api/" + path, data)
                        self.assertTrue(queued.wait(timeout=5))
                        backup.restore_from_path(copy)
                    self.assertEqual(response.result(timeout=5)[0], 401)
                self.assertEqual(self.c.login()[0], 200)
                self.assertIsNone(self.conn.execute("SELECT id FROM items").fetchone())

    def test_preview_does_not_hold_write_lock(self):
        path = backup.backup_path(backup.create_backup())
        started, resume = threading.Event(), threading.Event()
        original = backup.validate_file

        def delayed(target):
            started.set()
            resume.wait(timeout=5)
            return original(target)

        with ThreadPoolExecutor(1) as pool, patch.object(backup, "validate_file", delayed):
            future = pool.submit(backup.restore_from_path, path, preview=True)
            try:
                self.assertTrue(started.wait(timeout=5))
                self.assertTrue(db.WRITE_LOCK.acquire(timeout=1))
                db.WRITE_LOCK.release()
            finally:
                resume.set()
            self.assertEqual(future.result(timeout=5)["copy"]["months"], 0)

    def test_subscription_and_price_revisions(self):
        record = self.call("POST", "subscriptions", dict(name="Prov", start_date="2031-02-01",
                           cycle="month", amount=150))["subscriptions"][0]
        path = f"subscriptions/{record['id']}"
        old = self.second("subscriptions")
        price = dict(valid_from="2031-03-01", amount=200)
        created = self.call("POST", path + "/prices", price)["subscriptions"][0]["prices"][-1]
        self.call("POST", path + "/prices", dict(price, amount=350), client=old, status=409)
        self.call("PATCH", path, dict(note="Gammal"), client=old, status=409)
        self.call("DELETE", path, client=old, status=409)
        self.call("GET", "subscriptions", client=old)
        self.call("PATCH", path, dict(note="Ny"))
        self.call("DELETE", f"sub-prices/{created['id']}", client=old, status=409)
        self.assertEqual(self.conn.execute("SELECT amount FROM sub_prices WHERE id=?", (created["id"],)).fetchone()[0], 200)

    def test_interrupted_upload_and_timeout(self):
        handler = object.__new__(server.Handler)
        handler.headers = Message()
        handler.headers["Content-Length"] = "16"
        handler._body = None
        handler.rfile = Mock()
        for result, status in [(b"kort", 400), (TimeoutError(), 408)]:
            handler.rfile.read.side_effect = [result]
            with self.assertRaises(server.ApiError) as e:
                handler.body_bytes(40)
            self.assertEqual(e.exception.status, status)
            self.assertTrue(handler.close_connection)
            self.assertIsNone(handler._body)

    def test_download_progress_and_timeout_do_not_append_error(self):
        handler = object.__new__(server.Handler)
        handler.headers = Message()
        handler._body = None
        handler._cookies = []
        handler.command = "GET"
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.send_response = Mock()
        handler.wfile = Mock()
        payload = b"fiktiv" * 100000
        handler._send(200, payload, "application/octet-stream")
        chunks = [c.args[0] for c in handler.wfile.write.call_args_list]
        self.assertLessEqual(max(map(len, chunks)), 65536)
        self.assertEqual(b"".join(chunks), payload)
        handler.send_response.reset_mock()
        handler.wfile.write.side_effect = [1, TimeoutError()]
        handler._send(200, payload, "application/octet-stream")
        handler.send_response.assert_called_once_with(200)
        self.assertTrue(handler.close_connection)

    def test_invalid_upload_lengths_leave_database_alone(self):
        for size in ("0", "-1", "1.5", "1_0", "fel", str(backup.MAX_BACKUP+1)):
            with self.subTest(size=size):
                self.call("POST", "restore-preview", raw=b"", headers={"Content-Length": size},
                          status=413 if size.isdigit() and int(size) > backup.MAX_BACKUP else 400)
        self.call("POST", "import/preview?year=2031", raw=b"", status=400)
        self.assertEqual(self.call("GET", "settings")["settings"]["weeks_per_month"], "4")
        self.assertEqual(backup.list_backups(), [])

    def test_unread_ambiguous_request_closes_connection(self):
        for key, value in (("Content-Length", "0"), ("Transfer-Encoding", "chunked")):
            c = http.client.HTTPConnection(*self.httpd.server_address, timeout=3)
            try:
                c.putrequest("POST", "/api/restore-preview")
                c.putheader("Content-Length", "0")
                c.putheader(key, value)
                c.endheaders()
                result = c.getresponse()
                self.assertEqual(result.status, 401)
                self.assertEqual(result.getheader("Connection"), "close")
            finally:
                c.close()


class Browser(ServerMixin, unittest.TestCase):
    def test_preview_cancel_and_stale_settings(self):
        from tests import test_ui
        if test_ui.sync_playwright is None:
            self.skipTest("Playwright saknas")
        self.c.setup()
        for year in (2031, 2032):
            self.c.req("POST", "/api/items", dict(year=year, month=1, kind="bill", label="Prov", budget=400))
        backup.create_backup()
        with test_ui.sync_playwright() as driver:
            browser = driver.chromium.launch()
            ctx = browser.new_context(locale="sv-SE")
            ctx.set_default_timeout(6000)
            p = ctx.new_page()
            p.goto(self.base + "/")
            p.get_by_label("Användarnamn").fill("testare")
            p.get_by_label("Lösenord").fill(PASSWORD)
            p.get_by_role("button", name="Logga in").click()
            p.wait_for_selector("#main h1")
            other = ctx.new_page()
            for page in [p, other]:
                page.goto(self.base + "/#/installningar/kopior")
                page.wait_for_selector(".backup-item")
            p.locator(".backup-item").get_by_text("Återställ", exact=True).click()
            dialog = p.get_by_role("dialog", name="Återställ säkerhetskopia")
            test_ui.expect(dialog).to_contain_text("2031–2032")
            test_ui.expect(dialog).to_contain_text("användarkontot")
            for width in (320, 390, 768, 1440):
                p.set_viewport_size({"width":width, "height":740})
                for theme in ("light","dark"):
                    p.evaluate("t=>applyTheme(t)", theme)
                    self.assertTrue(dialog.evaluate("""el=>[el,el.querySelector('.d-body'),el.querySelector('.d-foot')]
                        .every(n=>n.scrollWidth<=n.clientWidth+1) && el.getBoundingClientRect().right<=innerWidth"""))
                    if test_ui.SHOTS:
                        dialog.screenshot(path=str(Path(test_ui.SHOTS)/f"restore-{width}-{theme}.png"))
            dialog.get_by_text("Avbryt").click()
            self.assertEqual(len(backup.list_backups()), 1)
            for page, value, message in [(p,"5","sparat."), (other,"6","Inställningen har ändrats")]:
                field = page.get_by_label("Veckor per månad", exact=False)
                field.fill(value)
                field.press("Tab")
                test_ui.expect(page.locator("#set-status")).to_contain_text(message)
            self.assertEqual(db.get_setting(self.conn, "weeks_per_month"), "5")
            browser.close()
