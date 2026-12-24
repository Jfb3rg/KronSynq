"""Säkerhetskopior: sqlite backup-API till separat fil, validering och återställning."""
import datetime as dt
import os
import re
import sqlite3
import stat
import tempfile

from . import db

NAME_RE = re.compile(r"^kronsynq-[0-9]{8}-[0-9]{6}(-[a-z0-9]+)?\.sqlite$")
MAX_BACKUP = 200 * 1024 * 1024


def backup_dir():
    d = os.environ.get("BACKUP_DIR") or os.path.join(db.data_dir(), "backups")
    os.makedirs(d, exist_ok=True)
    return d


def create_backup(tag="", path=None):
    with db.WRITE_LOCK:
        return _create_backup(tag, path)


def _create_backup(tag, source):
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"kronsynq-{ts}{('-' + tag) if tag else ''}.sqlite"
    path = os.path.join(backup_dir(), name)
    i = 1
    while any(os.path.lexists(path + suffix) for suffix in ("", "-wal", "-shm", "-journal")):
        name = f"kronsynq-{ts}-{tag or 'k'}{i}.sqlite"
        path = os.path.join(backup_dir(), name)
        i += 1
    src = db.connect(source)
    try:
        # Reservera namnet exklusivt innan SQLite skriver till filen.
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        try:
            dst = sqlite3.connect(path)
            try:
                src.backup(dst)
                dst.execute("PRAGMA journal_mode=DELETE")
            finally:
                dst.close()
        except Exception:
            os.unlink(path)
            raise
    finally:
        src.close()
    return name


def _entry(name):
    if not NAME_RE.fullmatch(name or ""):
        raise ValueError("Ogiltigt namn på säkerhetskopia")
    path = os.path.join(backup_dir(), name)
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise FileNotFoundError(name)
    return path, {"name": name, "size": st.st_size,
                  "revision": f"{st.st_ino}-{st.st_ctime_ns}-{st.st_size}",
                  "created": dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")}


def list_backups():
    out = []
    with db.WRITE_LOCK:
        for name in sorted(os.listdir(backup_dir()), reverse=True):
            try:
                out.append(_entry(name)[1])
            except (FileNotFoundError, ValueError):
                continue
    return out


def backup_path(name):
    return _entry(name)[0]


def delete_backup(name, revision):
    with db.WRITE_LOCK:
        path, entry = _entry(name)
        if entry["revision"] != revision:
            raise ValueError("Kopian har ändrats. Ladda om listan och kontrollera filen.")
        os.unlink(path)
        # Äldre kopior kan ha fått egna SQLite-sidofiler när de lästes.
        for suffix in ("-wal", "-shm", "-journal"):
            try:
                if stat.S_ISREG(os.lstat(path + suffix).st_mode):
                    os.unlink(path + suffix)
            except FileNotFoundError:
                pass


def validate_file(path):
    """Kontrollera att filen är en giltig KronSynq-databas. Returnerar felmeddelande eller None."""
    with open(path, "rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            return "Filen är ingen SQLite-databas."
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                return "Databasen är skadad (integrity_check)."
            meta = dict(c.execute("SELECT key, value FROM meta").fetchall())
            if meta.get("app") != db.APP_ID:
                return "Filen är inte en säkerhetskopia från KronSynq."
            if int(meta.get("schema_version", "0")) > db.SCHEMA_VERSION:
                return "Säkerhetskopian är från en nyare version."
            if not c.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
                return "Säkerhetskopian saknar användare."
            for t in ("months", "items", "accounts"):
                c.execute(f"SELECT COUNT(*) FROM {t}")
        finally:
            c.close()
    except sqlite3.DatabaseError as e:
        return f"Kunde inte läsa databasen: {e}"
    return None


def restore_from_path(path):
    """Återställ från fil. Tar automatisk säkerhetskopia av nuvarande läge först. Returnerar namnet på den."""
    err = validate_file(path)
    if err:
        raise ValueError(err)
    with db.WRITE_LOCK:
        pre = create_backup("foreaterstallning")
        src = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        dst = db.connect()
        try:
            src.backup(dst)
            dst.execute("DELETE FROM sessions")  # alla måste logga in igen
        finally:
            src.close()
            dst.close()
    db.init_db()  # migrera äldre schema vid behov
    return pre


def restore_from_bytes(data):
    if len(data) > MAX_BACKUP:
        raise ValueError("Filen är för stor.")
    fd, tmp = tempfile.mkstemp(suffix=".sqlite", dir=backup_dir())
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return restore_from_path(tmp)
    finally:
        for suf in ("", "-wal", "-shm"):
            try:
                os.remove(tmp + suf)
            except OSError:
                pass
