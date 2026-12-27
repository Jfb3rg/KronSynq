"""Alla återställningar sker mot en tillfällig databas med fiktiva uppgifter."""
from contextlib import closing
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

from app import backup, db
from tests.helpers import PASSWORD, ServerMixin


class Restore(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.c.req("POST", "/api/items", dict(year=2031, month=3, kind="bill", label="Prov", budget=1700))
        self.name = backup.create_backup()
        self.path = Path(backup.backup_path(self.name))
        self.conn.execute("UPDATE items SET budget=2300")
        self.before = self.snapshot()

    def snapshot(self):
        return [tuple(r) for r in self.conn.execute("SELECT * FROM items")], [
            tuple(r) for r in self.conn.execute("SELECT token_hash, user_id, csrf FROM sessions")]

    def confirmation(self):
        revision = backup.list_backups()[0]["revision"]
        _, preview, _ = self.c.req("POST", f"/api/backups/{self.name}/preview", {"revision": revision})
        return {"password": PASSWORD, "revision": revision, "token": preview.get("token", "")}

    def rejected(self):
        raw = self.path.read_bytes()
        confirmation = self.confirmation()
        for upload in (False, True):
            with self.subTest(upload=upload):
                if upload:
                    result = self.c.req("POST", "/api/restore-upload", raw=raw,
                                        headers={"X-Confirm-Password": PASSWORD, "X-KronSynq-Preview": confirmation["token"]})
                else:
                    result = self.c.req("POST", f"/api/backups/{self.name}/restore", confirmation)
                self.assertEqual(result[0], 400, result[1])
                self.assertEqual(self.snapshot(), self.before)
                self.assertEqual(self.c.req("GET", "/api/month/2031/3")[0], 200)
                self.assertEqual(self.path.read_bytes(), raw)
                self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_broken_reference(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("ALTER TABLE subscriptions DROP COLUMN anchor_day")
            conn.execute("UPDATE meta SET value='2' WHERE key='schema_version'")
            conn.execute("UPDATE items SET month_id=999")
            conn.commit()
        self.rejected()

    def test_failed_migration(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("ALTER TABLE subscriptions DROP COLUMN anchor_day")
        with patch("app.db.init_db", side_effect=sqlite3.DatabaseError("Avbruten migrering")):
            self.rejected()

    def test_missing_column(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("ALTER TABLE users DROP COLUMN pw_hash")
        self.rejected()

    def test_invalid_safety_copy(self):
        check = backup.validate_file
        def validate(path):
            return "Fel i förkopian" if "foreaterstallning" in str(path) else check(path)
        with patch("app.backup.validate_file", side_effect=validate):
            self.rejected()

    def test_schema2_restore_and_relogin(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("ALTER TABLE subscriptions DROP COLUMN anchor_day")
            conn.execute("UPDATE meta SET value='2' WHERE key='schema_version'")
            conn.commit()
        raw = self.path.read_bytes()
        status, data, _ = self.c.req("POST", f"/api/backups/{self.name}/restore", self.confirmation())
        self.assertEqual(status, 200, data)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(self.c.req("GET", "/api/month/2031/3")[0], 401)
        self.assertEqual(self.c.login()[0], 200)
        self.assertEqual(self.conn.execute("SELECT budget FROM items").fetchone()[0], 1700)
        self.assertIn("anchor_day", {r["name"] for r in self.conn.execute("PRAGMA table_info(subscriptions)")})
        with closing(db.connect(backup.backup_path(data["pre_restore_backup"]))) as old:
            self.assertEqual(old.execute("SELECT budget FROM items").fetchone()[0], 2300)
