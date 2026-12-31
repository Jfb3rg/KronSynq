"""Alla prov använder egna tillfälliga mappar och fiktiva konton."""
import datetime as dt
import errno
import os
from pathlib import Path
import shutil
import sqlite3
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

from app import backup, backup_schedule as schedule, db
from tests import test_ui
from tests.helpers import Client, PASSWORD, ServerMixin, TempDataMixin

API = "/api/backup-schedule"
DAILY = dict(schedule.DEFAULT, frequency="daily")


class Calendar(unittest.TestCase):
    def test_calendar(self):
        for mode, start, end in [
            ("off", "2028-01-01T00:00", None),
            ("daily", "2028-01-31T02:59", "2028-01-31T03:00"),
            ("daily", "2028-02-29T03:00", "2028-03-01T03:00"),
            ("weekly", "2028-01-02T03:00", "2028-01-03T03:00"),
            ("weekly", "2028-01-03T03:00", "2028-01-10T03:00"),
            ("monthly", "2027-01-31T03:00", "2027-02-28T03:00"),
            ("monthly", "2028-01-31T03:00", "2028-02-29T03:00"),
            ("monthly", "2028-02-29T03:00", "2028-03-31T03:00"),
            ("monthly", "2028-12-31T03:00", "2029-01-31T03:00"),
        ]:
            with self.subTest(mode=mode, start=start):
                cfg = dict(DAILY, frequency=mode, day=31)
                self.assertEqual(schedule.stamp(schedule.next_run(cfg, dt.datetime.fromisoformat(start))), end)

    def test_invalid_choices(self):
        for field, value in [("time", "24:00"), ("time", "3:07"), ("time", None), ("frequency", "hourly"),
                             ("day", 32), ("weekday", -1), ("keep", True), ("keep", -3), ("keep", 1.5),
                             ("keep", 10000), ("path", "/")]:
            with self.subTest(field=field), self.assertRaises(schedule.ScheduleError):
                schedule.options(dict(DAILY, **{field: value}))


class Scheduled(TempDataMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.conn.execute("INSERT INTO users(username,pw_hash) VALUES('prov','prov')")
        self.state = Path(self.tmp) / "backup_schedule.sqlite"

    def enable(self, **kw):
        cfg = dict(DAILY, **kw)
        rev = schedule.status()["revision"]
        plan = schedule.preview(cfg, rev)
        saved = schedule.save(cfg, rev, plan["token"])
        return dt.datetime.fromisoformat(saved["due"]) if saved["due"] else None

    def test_off_and_preview_are_read_only(self):
        self.assertEqual(schedule.status()["settings"]["frequency"], "off")
        self.assertIsNone(schedule.run_due())
        schedule.preview(DAILY, 0)
        self.assertFalse(self.state.exists())
        self.assertFalse((Path(self.tmp) / "backups").exists())

    def test_catch_up_after_restart_and_duplicate_ticks(self):
        due = self.enable()
        self.assertIsNone(schedule.run_due(due - dt.timedelta(seconds=1)))
        later = due + dt.timedelta(days=40, minutes=15)
        with ThreadPoolExecutor(4) as pool:
            names = list(pool.map(schedule.run_due, [later] * 4))
        self.assertEqual(sum(bool(n) for n in names), 1)
        self.assertEqual(len(backup.list_backups()), 1)
        self.assertEqual(schedule.status()["last_ok"], schedule.stamp(later))
        self.assertEqual(schedule.status()["due"], schedule.stamp(due + dt.timedelta(days=41)))
        self.assertIsNone(schedule.run_due(due))
        self.enable(frequency="off")
        self.assertIsNone(schedule.run_due(later + dt.timedelta(days=10)))
        self.assertEqual(len(backup.list_backups()), 1)

    def test_wall_clock_jumps_and_repeated_hour(self):
        self.enable(time="02:30")
        year = dt.date.today().year + 1
        self.assertTrue(schedule.run_due(dt.datetime(year, 3, 28, 3, 0)))
        self.assertTrue(schedule.run_due(dt.datetime(year, 10, 31, 2, 30)))
        self.assertIsNone(schedule.run_due(dt.datetime(year, 10, 31, 2, 30, fold=1)))
        self.assertEqual(len(backup.list_backups()), 2)

    def test_only_registered_unchanged_files_are_removed(self):
        protected = [backup.create_backup(tag) for tag in ("", "foreaterstallning", "foremanadsrensning",
                                                           "foreersattning", "auto" + "0"*16)]
        due = self.enable(keep=2)
        names = [schedule.run_due(due + dt.timedelta(days=n)) for n in range(2)]
        cfg = dict(DAILY, keep=2)
        plan = schedule.preview(cfg, 1)
        self.assertEqual((plan["count"], plan["remove"]), (2, 1))
        self.assertEqual(plan["bytes"], os.stat(backup.backup_path(names[0])).st_size)
        self.assertEqual(len(backup.list_backups()), 7)
        third = schedule.run_due(due + dt.timedelta(days=2))
        self.assertEqual({e["name"] for e in backup.list_backups()}, set(protected + [names[1], third]))
        self.assertIsNone(backup.validate_file(backup.backup_path(third)))

    def test_bounded_cleanup_matches_preview_and_starts_with_oldest(self):
        due = self.enable()
        first, second = [schedule.run_due(due + dt.timedelta(days=i)) for i in range(2)]
        with patch("app.backup_schedule.MAX_PRUNE", 1):
            plan = schedule.preview(dict(DAILY, keep=1), 1)
            self.assertEqual(plan["remove"], 1)
            self.enable(keep=1)
            schedule.run_due(due + dt.timedelta(days=2))
        remaining = {e["name"] for e in backup.list_backups()}
        self.assertIn(second, remaining)
        self.assertNotIn(first, remaining)
        self.assertIn("fortsätter", schedule.status()["error"])

    def test_replaced_linked_and_foreign_files_survive(self):
        due = self.enable()
        paths = [Path(backup.backup_path(schedule.run_due(due + dt.timedelta(days=i)))) for i in range(4)]
        paths[0].write_bytes(b"ny fil")
        paths[1].unlink()
        paths[1].symlink_to(paths[0])
        paths[2].with_suffix(".annan").hardlink_to(paths[2])
        Path(str(paths[3])+"-journal").write_bytes(b"egen fil")
        later = self.enable(keep=1) + dt.timedelta(days=5)
        self.assertTrue(schedule.run_due(later))
        self.assertTrue(all(path.exists() for path in paths))
        self.assertEqual(paths[0].read_bytes(), b"ny fil")
        self.assertTrue(paths[1].is_symlink())

    def test_file_replaced_after_preview(self):
        due = self.enable()
        old = Path(backup.backup_path(schedule.run_due(due)))
        cfg = dict(DAILY, keep=1)
        token = schedule.preview(cfg, 1)["token"]
        old.write_bytes(b"okand")
        with self.assertRaises(schedule.ScheduleError):
            schedule.save(cfg, 1, token)
        self.assertEqual(schedule.status()["settings"]["keep"], 0)

    def test_failed_or_unverified_copy_never_prunes(self):
        due = self.enable(keep=1)
        first = schedule.run_due(due)
        later = due + dt.timedelta(days=1)
        for failure in (patch("app.backup._create_backup", side_effect=OSError(errno.ENOSPC, "full")),
                        patch("app.backup.validate_file", return_value="fel")):
            with failure:
                self.assertIsNone(schedule.run_due(later))
            self.assertTrue(schedule.status()["error"])
            self.assertEqual(schedule.status()["retry"], schedule.stamp(later + schedule.RETRY))
            self.assertEqual([e["name"] for e in backup.list_backups()], [first])
            self.assertIsNone(schedule.run_due(later + dt.timedelta(minutes=14)))
            later += schedule.RETRY
        current = schedule.run_due(later)
        self.assertEqual([e["name"] for e in backup.list_backups()], [current])
        self.assertIsNone(schedule.status()["error"])
        self.assertIsNone(schedule.status()["retry"])

    def test_unavailable_destination_does_not_fall_back(self):
        external = Path(self.tmp)/"extra"
        external.mkdir()
        with patch.dict(os.environ, BACKUP_DIR=str(external)):
            due = self.enable(keep=1)
            external.rmdir()
            schedule.run_due(due)
            self.assertTrue(schedule.status()["error"])
            self.assertFalse((Path(self.tmp)/"backups").exists())
            self.enable(frequency="off")
        self.assertIsNone(schedule.status()["due"])

    def test_unregistered_copy_on_new_mount_survives(self):
        due = self.enable(keep=1)
        first = Path(backup.backup_path(schedule.run_due(due)))
        external = Path(self.tmp)/"extra"
        external.mkdir()
        shutil.copyfile(first, external / first.name)
        with patch.dict(os.environ, BACKUP_DIR=str(external)):
            schedule.run_due(due + dt.timedelta(days=1))
            schedule.run_due(due + dt.timedelta(days=2))
            self.assertEqual(len(backup.list_backups()), 2)
            self.assertTrue((external / first.name).exists())
        self.assertTrue(first.exists())

    def test_successful_copy_and_failed_pruning(self):
        due = self.enable(keep=1)
        schedule.run_due(due)
        now = due + dt.timedelta(days=1)
        with patch("app.backup_schedule._prune", side_effect=OSError):
            self.assertTrue(schedule.run_due(now))
        self.assertIn("gallringen", schedule.status()["error"])
        self.assertIsNone(schedule.run_due(now))
        self.assertEqual(len(backup.list_backups()), 2)

    def test_restoring_old_copy_does_not_restore_schedule(self):
        due = self.enable(keep=1)
        first = schedule.run_due(due)
        self.enable(frequency="off")
        backup.restore_from_path(backup.backup_path(first))
        self.assertIsNone(schedule.status()["due"])

    def test_registration_failure_does_not_duplicate_copies(self):
        due = self.enable(keep=1)
        with closing(sqlite3.connect(self.state)) as c, c:
            c.execute("""CREATE TRIGGER full BEFORE INSERT ON copies
                         BEGIN SELECT RAISE(FAIL, 'full'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            schedule.run_due(due)
        original = backup.list_backups()
        self.assertEqual(len(original), 1)
        schedule.run_due(due + schedule.RETRY)
        self.assertIn("oregistrerad", schedule.status()["error"])
        schedule.run_due(due + 2*schedule.RETRY)
        self.assertEqual(original, backup.list_backups())

    def test_empty_schedule_after_interruption(self):
        self.state.touch()
        self.assertEqual(schedule.status()["revision"], 0)
        due = self.enable()
        self.assertTrue(schedule.run_due(due))

    def test_changed_metadata_protects_copy_and_gives_warning(self):
        due = self.enable(keep=1)
        path = Path(backup.backup_path(schedule.run_due(due)))
        os.utime(path, (7, 7))
        self.assertTrue(schedule.run_due(due + dt.timedelta(days=1)))
        self.assertTrue(path.is_file())
        self.assertIn("kopior har ändrats", schedule.status()["error"])

    def test_pending_copy_is_retried_and_database_lock_is_free(self):
        due = self.enable()
        with patch("app.backup._create_backup", side_effect=OSError):
            schedule.run_due(due)
        with closing(sqlite3.connect(self.state)) as c, c:
            name, = c.execute("SELECT pending FROM schedule").fetchone()
        work = Path(self.tmp) / "backups" / (".prov-" + name)
        work.mkdir()
        (work/name).write_text("ofullständig")
        original = backup.validate_file
        def verify(path):
            with ThreadPoolExecutor(1) as pool:
                self.assertTrue(pool.submit(can_write).result(timeout=3))
            return original(path)
        def can_write():
            if not db.WRITE_LOCK.acquire(timeout=1):
                return False
            db.WRITE_LOCK.release()
            return True
        with patch("app.backup.validate_file", side_effect=verify):
            self.assertEqual(schedule.run_due(due + schedule.RETRY), name)
        self.assertFalse(work.exists())
        self.assertEqual(len(backup.list_backups()), 1)

    def test_worker_stops_and_recovers_from_database_error(self):
        stop = threading.Event()
        self.state.write_bytes(b"fel")
        with self.assertRaises(sqlite3.DatabaseError):
            schedule.status()
        with self.assertLogs(level="ERROR"), patch.object(stop, "wait", return_value=True):
            schedule.worker(stop)
        self.state.unlink()
        self.assertTrue(schedule.status()["error"])
        with patch.object(stop, "wait", return_value=True):
            schedule.worker(stop)
        self.assertFalse(schedule.status()["error"])


class ScheduleApi(ServerMixin, unittest.TestCase):
    def test_authentication_preview_and_opt_in(self):
        self.c.setup()
        settings = dict(DAILY, keep=7)
        body = {"settings": settings, "revision": 0}
        self.assertEqual(Client(self.base).req("GET", API)[0], 401)
        self.assertEqual(self.c.req("POST", API, body, csrf=False)[0], 403)
        self.assertEqual(self.c.req("POST", API+"/preview", dict(body, settings={}))[0], 400)
        status, preview, _ = self.c.req("POST", API+"/preview", body)
        self.assertEqual(status, 200)
        self.assertEqual(self.c.req("GET", API)[1]["revision"], 0)
        body["token"] = preview["token"]
        self.assertEqual(self.c.req("POST", API, body)[0], 403)
        self.assertEqual(self.c.req("POST", API, dict(body, password="fel"))[0], 403)
        body["password"] = PASSWORD
        self.assertEqual(self.c.req("POST", API, dict(body, token="fel"))[0], 400)
        self.assertEqual(self.c.req("POST", API, body)[0], 200)
        self.assertEqual(self.c.req("POST", API, body)[0], 400)
        self.assertEqual(self.c.req("GET", API)[1]["settings"], settings)
        self.assertFalse(backup.list_backups())


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class ScheduleBrowser(ServerMixin, unittest.TestCase):
    def test_schedule_review_save_reload_and_disable(self):
        self.c.setup()
        with test_ui.sync_playwright() as driver:
            browser = driver.chromium.launch()
            p = browser.new_page(viewport={"width": 390, "height": 850}, locale="sv-SE")
            p.set_default_timeout(7000)
            p.goto(self.base + "/")
            p.get_by_label("Användarnamn").fill("testare")
            p.get_by_label("Lösenord").fill(PASSWORD)
            p.get_by_role("button", name="Logga in").click()
            p.locator("nav").wait_for()
            p.goto(self.base + "/#/installningar/kopior")
            box = p.locator("#kopior .schedule")
            box.get_by_text("Automatisk säkerhetskopiering · Av").click()
            mode = box.get_by_role("combobox", name="Intervall")
            mode.select_option("weekly")
            box.get_by_role("combobox", name="Veckodag").select_option("5")
            mode.select_option("monthly")
            box.get_by_label("Dag i månaden").fill("31")
            box.get_by_label("Tid på servern").fill("04:27")
            box.get_by_label("Ta bort äldre automatiska kopior").check()
            box.get_by_label("Antal automatiska kopior").fill("4")
            test_ui.expect(box.locator("summary")).to_contain_text("Ej sparat")
            for width in (320, 390, 768, 1440):
                p.set_viewport_size({"width":width, "height":850})
                for theme in ("light","dark"):
                    p.emulate_media(color_scheme=theme)
                    self.assertTrue(box.evaluate("e=>e.scrollWidth<=e.clientWidth+1"))
                    test_ui.shot(p, f"schema-{width}-{theme}.png")
            box.get_by_text("Granska schema").click()
            dialog = p.locator("dialog")
            test_ui.expect(dialog).to_contain_text("Inget raderas nu")
            dialog.get_by_text("Avbryt").click()
            self.assertEqual(schedule.status()["revision"], 0)
            self.assertFalse((Path(self.tmp)/"backups").exists())
            box.get_by_text("Granska schema").click()
            dialog.get_by_label("Bekräfta gallring med lösenord").fill(PASSWORD)
            dialog.get_by_text("Spara schema").click()
            test_ui.expect(box).to_contain_text("Nästa kopia")
            p.reload()
            box.get_by_text("Automatisk säkerhetskopiering · Månadsvis").click()
            test_ui.expect(box.get_by_label("Antal automatiska kopior")).to_have_value("4")
            test_ui.expect(box.get_by_label("Tid på servern")).to_have_value("04:27")
            mode.select_option("off")
            box.get_by_text("Granska schema").click()
            dialog.get_by_text("Spara schema").click()
            test_ui.expect(box).to_contain_text("Automatisk säkerhetskopiering · Av")
            self.assertIsNone(schedule.status()["due"])
            browser.close()
