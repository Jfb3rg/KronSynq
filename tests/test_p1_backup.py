"""Två kopiemappar, misslyckade skrivningar och återställning med Unicode."""
import errno
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from app import backup
from tests.helpers import PASSWORD, ServerMixin
from tests import test_ui


class BackupLocations(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.extra = Path(self.tmp) / "separat"
        self.default = Path(self.tmp) / "backups"

    def test_separate_destination_and_identical_names(self):
        name = backup.create_backup()
        self.extra.mkdir()
        shutil.copyfile(self.default / name, self.extra / name)
        self.conn.execute("UPDATE accounts SET name='Senare' WHERE id=1")
        with patch.dict(os.environ, BACKUP_DIR=str(self.extra)):
            self.assertEqual(self.c.req("POST", "/api/backups/check", {})[0], 200)
            self.assertEqual(list(self.extra.iterdir()), [self.extra / name])
            overview = self.c.req("GET", "/api/backups")[1]
            self.assertTrue(overview["locations"][1]["verified"])
            self.assertEqual({b["source"] for b in overview["backups"]}, {"external", "data"})
            url = "/api/backups/" + name
            self.assertEqual(self.c.req("GET", url+"?source=../")[0], 404)
            self.assertEqual(self.c.req("GET", url+"?source=data")[1], (self.default / name).read_bytes())
            by_source = {b["source"]: b["revision"] for b in overview["backups"]}
            body = dict(password=PASSWORD, revision=by_source["external"])
            self.assertEqual(self.c.req("DELETE", url+"?source=data", body)[0], 409)
            self.assertEqual(self.c.req("DELETE", url+"?source=external", body)[0], 200)
            self.assertFalse((self.extra / name).exists())
            self.assertTrue((self.default / name).exists())
            restore = url + "/restore?source=data"
            self.assertEqual(self.c.req("POST", restore, body)[0], 400)
            body["revision"] = by_source["data"]
            pre = self.c.req("POST", url + "/preview?source=data", body)[1]
            body["token"] = pre["token"]
            status, data, _ = self.c.req("POST", restore, body)
            self.assertEqual(status, 200, data)
            self.assertTrue((self.extra / data["pre_restore_backup"]).exists())
            self.assertEqual(self.conn.execute("SELECT name FROM accounts WHERE id=1").fetchone()[0], "Lönekonto")

    def test_newest_invalid_copy_is_not_reported_as_verified(self):
        old = Path(backup.backup_path(backup.create_backup()))
        os.utime(old, (10, 10))
        bad = self.default / "kronsynq-20310102-112233.sqlite"
        bad.write_bytes(b"fel")
        status = backup.overview()["locations"][0]
        self.assertIn("warning", status)
        self.assertEqual(status["verified"], next(e["created"] for e in backup.list_backups() if e["name"] == old.name))

    def test_listing_does_not_create_directories_or_fall_back(self):
        self.assertEqual(self.c.req("GET", "/api/backups")[1]["backups"], [])
        self.assertFalse(self.default.exists())
        with patch.dict(os.environ, BACKUP_DIR=str(self.extra)):
            for kind in ("saknas", "fil", "länk"):
                if kind == "fil":
                    self.extra.touch()
                if kind == "länk":
                    self.extra.unlink()
                    self.extra.symlink_to(self.tmp)
                listing = self.c.req("GET", "/api/backups")
                self.assertEqual(listing[0], 200)
                self.assertIn("error", listing[1]["locations"][1])
                self.assertEqual(self.c.req("POST", "/api/backups/check", {})[0], 503)
                self.assertEqual(self.c.req("POST", "/api/backups", {})[0], 500)
                self.assertFalse(self.default.exists())
                if kind == "saknas":
                    self.assertFalse(self.extra.exists())

    def test_failed_write_preserves_month(self):
        month = self.c.req("POST", "/api/items", dict(year=2031, month=4, kind="bill", budget=1234))[1]
        confirm = dict(password=PASSWORD, revision=month["clear"]["revision"])
        for code in (errno.EROFS, errno.ENOSPC):
            with patch("app.backup.os.open", side_effect=OSError(code, "Skrivfel")):
                self.assertEqual(self.c.req("POST", "/api/backups/check", {})[0], 503)
                self.assertEqual(self.c.req("DELETE", "/api/month/2031/4", confirm)[0], 500)
            self.assertEqual(self.conn.execute("SELECT budget FROM items").fetchone()[0], 1234)
            self.assertEqual(backup.list_backups(), [])

    def test_unmounted_directory_in_container(self):
        self.extra.mkdir()
        with patch.dict(os.environ, KRONSYNQ_CONTAINER="1", BACKUP_DIR=str(self.extra)):
            backup.remember_mount()
            self.assertRaises(OSError, backup.create_backup)
        with patch.dict(os.environ, KRONSYNQ_CONTAINER="1"):
            self.assertIn("error", backup.overview()["locations"][1])
            self.assertRaises(OSError, backup.create_backup)
        self.assertFalse(self.default.exists())

    def test_upload_invalid_confirmation(self):
        contents = Path(backup.backup_path(backup.create_backup())).read_bytes()
        for prefix, status in [(b"", 400), (b"\xff\n", 400), (b"[]\n", 400),
                               (json.dumps("fel€").encode() + b"\n", 403)]:
            response = self.c.req("POST", "/api/restore-upload", raw=prefix+contents,
                                  headers={"X-KronSynq-Upload": "1"})
            self.assertEqual(response[0], status)
        self.assertEqual(len(backup.list_backups()), 1)


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class BackupBrowser(ServerMixin, unittest.TestCase):
    def test_settings_retry_cancel_and_upload(self):
        pw = "Fiktiv-Åäö-€-🌿"
        self.c.setup(pw=pw)
        path = backup.backup_path(backup.create_backup())
        with test_ui.sync_playwright() as driver:
            browser = driver.chromium.launch()
            p = browser.new_page(viewport={"width": 390, "height": 800})
            p.set_default_timeout(5000)
            p.goto(self.base + "/")
            p.get_by_label("Användarnamn").fill("testare")
            p.get_by_label("Lösenord").fill(pw)
            p.get_by_role("button", name="Logga in").click()
            p.wait_for_selector("text=Ingen budget för")
            p.route("**/api/backups", lambda r: r.fulfill(status=500, body="Fel"), times=1)
            p.goto(self.base + "/#/installningar/kopior")
            p.get_by_text("Utseende och beräkning").wait_for()
            p.get_by_text("Försök igen").click()
            p.locator(".backup-item").wait_for()
            p.get_by_text("Kontrollera mapp").click()
            p.get_by_text("Skriv- och läsprovet lyckades", exact=False).wait_for()
            p.get_by_text("Ladda upp från dator").click()
            p.get_by_label("Välj SQLite-säkerhetskopia").set_input_files(path)
            p.get_by_text("Återställ från fil", exact=True).click()
            p.locator("dialog").get_by_text("Avbryt").click()
            self.assertEqual(len(backup.list_backups()), 1)
            p.get_by_text("Återställ från fil", exact=True).click()
            dialog = p.locator("dialog")
            dialog.get_by_label("Bekräfta med lösenord").fill(pw)
            dialog.get_by_role("button", name="Återställ", exact=True).click()
            p.get_by_role("button", name="Logga in").wait_for()
            self.assertEqual(len(backup.list_backups()), 2)
            browser.close()
        self.c.login(pw=pw)
