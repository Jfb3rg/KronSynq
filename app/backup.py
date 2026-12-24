"""Säkerhetskopior: sqlite backup-API till separat fil, validering och återställning."""
import datetime as dt
import os
import re
import sqlite3
import tempfile

from . import db

NAME_RE = re.compile(r"^kronsynq-[0-9]{8}-[0-9]{6}(-[a-z0-9]+)?\.sqlite$")
MAX_BACKUP = 200 * 1024 * 1024


def backup_dir():
    d = os.environ.get("BACKUP_DIR") or os.path.join(db.data_dir(), "backups")
    os.makedirs(d, exist_ok=True)
    return d


def create_backup(tag="", path=None):
    source = path
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"kronsynq-{ts}{('-' + tag) if tag else ''}.sqlite"
    path = os.path.join(backup_dir(), name)
    i = 1
    while os.path.exists(path):
        name = f"kronsynq-{ts}-{tag or 'k'}{i}.sqlite"
        path = os.path.join(backup_dir(), name)
        i += 1
    with db.WRITE_LOCK:
        src = db.connect(source)
        dst = sqlite3.connect(path)
        os.chmod(path, 0o600)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    return name


def list_backups():
    out = []
    for n in sorted(os.listdir(backup_dir()), reverse=True):
        if NAME_RE.match(n):
            st = os.stat(os.path.join(backup_dir(), n))
            out.append({"name": n, "size": st.st_size,
                        "created": dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
    return out


def backup_path(name):
    if not NAME_RE.match(name or ""):
        raise ValueError("Ogiltigt namn på säkerhetskopia")
    p = os.path.join(backup_dir(), name)
    if not os.path.isfile(p):
        raise FileNotFoundError(name)
    return p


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
