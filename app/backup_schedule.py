"""Lokalt schema och register över verifierade, automatiska säkerhetskopior."""
import calendar
from contextlib import closing, contextmanager
import datetime as dt
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time

from . import backup, db


DEFAULT = dict(frequency="off", time="03:00", weekday=0, day=1, keep=0)
RETRY = dt.timedelta(minutes=15)
MAX_PRUNE = 50
STORAGE_ERROR = "Kontrollera kopiemappen, skrivrättigheterna och ledigt utrymme."
STATE_ERROR = "Kunde inte läsa eller spara schemat. Kontrollera datamappen och ledigt utrymme."


_worker_error = None


class ScheduleError(ValueError):
    pass


def options(values):
    if not isinstance(values, dict) or values.keys() != DEFAULT.keys():
        raise ScheduleError("Ange ett fullständigt schema.")
    freq = values["frequency"]
    if freq not in ("off", "daily", "weekly", "monthly"):
        raise ScheduleError("Välj hur ofta en kopia ska skapas.")
    if not isinstance(values["time"], str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", values["time"]):
        raise ScheduleError("Ange tiden som timmar och minuter.")
    for key, low, high in (("weekday", 0, 6), ("day", 1, 31), ("keep", 0, 9999)):
        if type(values[key]) is not int or not low <= values[key] <= high:
            raise ScheduleError("Kontrollera veckodag, dag i månaden och antal kopior.")
    return dict(values, keep=0 if freq == "off" else values["keep"])


def next_run(cfg, now):
    """Nästa lokala klockslag. En kort månad ändrar aldrig den valda dagen."""
    freq = cfg["frequency"]
    if freq == "off":
        return None
    clock = dt.time.fromisoformat(cfg["time"])
    target = dt.datetime.combine(now.date(), clock)
    if freq == "monthly":
        def in_month(year, month):
            day = min(cfg["day"], calendar.monthrange(year, month)[1])
            return target.replace(year=year, month=month, day=day)
        date = in_month(now.year, now.month)
        if date <= now:
            date = in_month(now.year + now.month // 12, now.month % 12 + 1)
        return date
    if freq == "weekly":
        target += dt.timedelta(days=(cfg["weekday"] - now.weekday()) % 7)
    if target <= now:
        target += dt.timedelta(days=7 if freq == "weekly" else 1)
    return target


def stamp(date):
    return date.isoformat(timespec="minutes") if date else None


@contextmanager
def _store(create=False):
    # Schemat tillhör installationen. En återställning får aldrig aktivera gallring.
    path = Path(db.data_dir()) / "backup_schedule.sqlite"
    if path.is_symlink():
        raise OSError(STATE_ERROR)
    if not create and not path.exists():
        yield None
        return
    with closing(sqlite3.connect(path, timeout=3)) as conn:
        if create:
            conn.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS schedule(
                  id INTEGER PRIMARY KEY CHECK(id=1), settings TEXT NOT NULL, due TEXT,
                  last_ok TEXT, retry TEXT, error TEXT, revision INTEGER NOT NULL, pending TEXT);
                CREATE TABLE IF NOT EXISTS copies(
                  id INTEGER PRIMARY KEY, directory TEXT NOT NULL, name TEXT NOT NULL,
                  revision TEXT NOT NULL, digest TEXT NOT NULL, UNIQUE(directory,name));
                COMMIT;
            """)
        elif conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('schedule','copies')").fetchone()[0] != 2:
            # Även en tom fil efter ett avbrott kan återanvändas vid nästa sparning.
            yield None
            return
        yield conn


def _read(conn):
    row = conn.execute("SELECT settings,due,last_ok,retry,error,revision FROM schedule").fetchone() if conn else None
    if not row:
        return dict(settings=DEFAULT.copy(), due=None, last_ok=None, retry=None, error=None, revision=0)
    return dict(settings=options(json.loads(row[0])), due=row[1], last_ok=row[2], retry=row[3],
                error=row[4], revision=row[5])


def status():
    with backup.FILE_LOCK, _store() as conn:
        state = _read(conn)
        if _worker_error:
            state["error"] = _worker_error
        state["zone"] = os.environ.get("TZ") or time.strftime("%Z")
        state["now"] = stamp(dt.datetime.now())
        return state


def _digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _registered(conn, directory, entries):
    """Sortera efter registrering, även när två körningar har samma lokala klockslag."""
    if conn is None:
        return []
    current = {(e["name"], e["revision"]): e for e in entries}
    rows = conn.execute("SELECT name,revision FROM copies WHERE directory=? ORDER BY id DESC", (str(directory),))
    return [current[key] for key in rows if key in current and backup.AUTO_NAME.fullmatch(key[0])]


def _preview(conn, cfg, revision, now):
    old = _read(conn)
    if type(revision) is not int or revision != old["revision"]:
        raise ScheduleError("Schemat har ändrats. Ladda om sidan innan du sparar.")
    directory, owned, pending = None, [], []
    if cfg["frequency"] != "off":
        directory = str(backup._directory())
        owned = _registered(conn, directory, backup.list_backups())
        if cfg["keep"]:
            # Nästa verifierade kopia kommer själv att ta en av platserna.
            pending = owned[cfg["keep"] - 1:][-MAX_PRUNE:]
    due = stamp(next_run(cfg, now))
    fingerprint = json.dumps([cfg, revision, directory, due, pending], sort_keys=True).encode()
    return dict(token=hashlib.sha256(fingerprint).hexdigest(), path=directory,
                due=due, count=len(owned), size=sum(e["size"] for e in owned),
                remove=len(pending), bytes=sum(e["size"] for e in pending))


def preview(cfg, revision):
    with backup.FILE_LOCK, _store() as conn:
        return _preview(conn, options(cfg), revision, dt.datetime.now())


def save(cfg, revision, token):
    cfg = options(cfg)
    with backup.FILE_LOCK:
        with _store() as conn:
            plan = _preview(conn, cfg, revision, dt.datetime.now())
        if token != plan["token"]:
            raise ScheduleError("Förhandsvisningen har ändrats. Granska schemat igen.")
        if plan["path"]:
            backup.check_directory()
        with _store(create=True) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if _read(conn)["revision"] != revision:
                raise ScheduleError("Schemat har ändrats. Ladda om sidan innan du sparar.")
            conn.execute("""INSERT INTO schedule(id,settings,due,revision) VALUES(1,?,?,1)
                ON CONFLICT(id) DO UPDATE SET settings=excluded.settings,due=excluded.due,
                    retry=NULL,error=NULL,pending=NULL,revision=revision+1""", (json.dumps(cfg), plan["due"]))
        global _worker_error
        _worker_error = None
        return status()


def _prune(conn, directory, newest, keep):
    if directory != backup._directory():
        raise OSError("Kopiemappen har ändrats.")
    entries = backup.list_backups()
    owned = _registered(conn, directory, entries)
    if not owned or owned[0] != newest:
        raise OSError("Den nya kopian har ändrats.")
    known = {row[0] for row in conn.execute("SELECT name FROM copies WHERE directory=?", (str(directory),))}
    changed = len(known.intersection(e["name"] for e in entries)) != len(owned)
    for old in reversed(owned[keep:][-MAX_PRUNE:]):
        # Kontrollera på nytt inför varje radering. Lämna även främmande sidofiler orörda.
        backup.backup_path(newest["name"], revision=newest["revision"])
        path = backup.backup_path(old["name"], revision=old["revision"])
        if any(os.path.lexists(path + suffix) for suffix in ("-wal", "-shm", "-journal")):
            changed = True
            continue
        digest, = conn.execute("SELECT digest FROM copies WHERE directory=? AND name=?",
                               (str(directory), old["name"])).fetchone()
        if _digest(path) != digest:
            changed = True
            continue
        backup.backup_path(newest["name"], revision=newest["revision"])
        os.unlink(backup.backup_path(old["name"], revision=old["revision"]))
        conn.execute("DELETE FROM copies WHERE directory=? AND name=?", (str(directory), old["name"]))

    if changed:
        conn.execute("UPDATE schedule SET error=?", ("Några äldre kopior har ändrats eller har sidofiler. De ligger kvar.",))
    elif len(owned) > keep + MAX_PRUNE:
        conn.execute("UPDATE schedule SET error=?", ("Fler äldre kopior finns kvar. Gallringen fortsätter vid nästa körning.",))


def run_due(now=None):
    """Ta igen högst en missad körning. Fillåset delas med återställning och manuell kopiering."""
    with backup.FILE_LOCK, _store() as conn:
        if conn is None:
            return
        state = _read(conn)
        now = now or dt.datetime.now()
        if not state["due"] or stamp(now) < (state["retry"] or state["due"]):
            return
        # Två serverprocesser får inte ta samma körning efter en omstart.
        conn.execute("BEGIN IMMEDIATE")
        state = _read(conn)
        if not state["due"] or stamp(now) < (state["retry"] or state["due"]):
            return
        cfg = state["settings"]
        pending, = conn.execute("SELECT pending FROM schedule").fetchone()
        name = pending or ("kronsynq-" + now.strftime("%Y%m%d-%H%M%S") + "-auto" + secrets.token_hex(8) + ".sqlite")
        if not backup.AUTO_NAME.fullmatch(name):
            raise ValueError(STATE_ERROR)
        # Ingen fil innan körningen reserverats på disk. Ett misslyckat INSERT efter
        # kopieringen kan då inte skapa ännu en fil vid varje återförsök.
        with conn:
            conn.execute("UPDATE schedule SET pending=?,retry=?,error=?",
                         (name, stamp(now + RETRY), "Väntar på att slutföra kopian."))
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT pending FROM schedule").fetchone()[0] != name:
            return
        try:
            directory = backup._directory(write=True)
            if os.path.lexists(directory / name):
                # Krasch efter namnbytet. En oregistrerad fil får inte övertas eller gallras.
                with conn:
                    conn.execute("UPDATE schedule SET due=?,pending=NULL,retry=NULL,error=?",
                                 (stamp(next_run(cfg, now)), "En oregistrerad kopia finns kvar. Kontrollera " + name))
                return
            path, entry = backup.create_automatic(directory, name)
            digest = _digest(path)
            backup.backup_path(name, revision=entry["revision"])
        except (OSError, sqlite3.Error, ValueError):
            with conn:
                conn.execute("UPDATE schedule SET retry=?,error=?",
                             (stamp(now + RETRY), "Kopian kunde inte verifieras eller sparas. " + STORAGE_ERROR))
            return
        # Registrera först en lyckad körning. Vid avbrott kan överflödiga kopior finnas kvar.
        with conn:
            conn.execute("INSERT INTO copies(directory,name,revision,digest) VALUES(?,?,?,?)",
                         (str(directory), name, entry["revision"], digest))
            conn.execute("UPDATE schedule SET last_ok=?,due=?,retry=NULL,error=NULL,pending=NULL",
                         (stamp(now), stamp(next_run(cfg, now))))
        if cfg["keep"]:
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if _read(conn)["revision"] == state["revision"]:
                        _prune(conn, directory, entry, cfg["keep"])
            except (OSError, sqlite3.Error, ValueError):
                with conn:
                    conn.execute("UPDATE schedule SET error=?", ("Kopian sparades men gallringen avbröts. " + STORAGE_ERROR,))
        return name


def worker(stop):
    global _worker_error
    while not stop.is_set():
        try:
            run_due()
            _worker_error = None
        except Exception:
            # Även en full datamapp ska ge ett synligt fel utan att tråden dör.
            _worker_error = STATE_ERROR
            logging.exception(STATE_ERROR)
            if stop.wait(RETRY.total_seconds()):
                break
        else:
            if stop.wait(30):
                break
