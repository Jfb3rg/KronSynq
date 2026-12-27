"""Säkerhetskopior: sqlite backup-API till separat fil, validering och återställning."""
from contextlib import closing, nullcontext
import datetime as dt
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import threading

from . import db

# Ta alltid databasens skrivlås först om båda behövs. Automatiken läser en
# SQLite-ögonblicksbild och håller bara fillåset under långsam lagring.
FILE_LOCK = threading.RLock()
NAME_RE = re.compile(r"^kronsynq-[0-9]{8}-[0-9]{6}(-[a-z0-9]+)?\.sqlite$")
AUTO_NAME = re.compile(r"kronsynq-\d{8}-\d{6}-auto[a-f0-9]{16}\.sqlite")
MAX_BACKUP = 200 * 1024 * 1024


def _mounted(path):
    # Även en bind-montering på samma filsystem har en egen rad i mountinfo.
    with open("/proc/self/mountinfo", encoding="utf-8", errors="replace") as mounts:
        return any(row.split()[4] == str(path).replace(" ", "\\040") for row in mounts)


def _locations():
    default = Path(db.data_dir()) / "backups"
    explicit = os.environ.get("BACKUP_DIR")
    external = Path(explicit or "/backup")
    marker = default.parent / ".separat-backup"
    paths = {"data": default}
    if explicit:
        if external != default:
            paths["external"] = external
    elif os.getenv("KRONSYNQ_CONTAINER") and (os.path.lexists(marker) or os.path.lexists(external)):
        paths["external"] = external
    return paths


def remember_mount():
    # Utanför databasen så att en återställning aldrig byter serverns destination.
    if os.getenv("KRONSYNQ_CONTAINER") and "external" in _locations():
        marker = Path(db.data_dir()) / ".separat-backup"
        if not os.path.lexists(marker):
            marker.touch(mode=0o600, exist_ok=False)


def _directory(source=None, *, write=False):
    paths = _locations()
    if source is None:
        source = "external" if "external" in paths else "data"
    if source not in paths:
        raise ValueError("Okänd kopiemapp.")
    path = paths[source]
    if not path.is_absolute() or path.is_symlink() or ".." in path.parts:
        raise OSError("Ogiltig kopiemapp.")
    if source == "external":
        if os.getenv("KRONSYNQ_CONTAINER") and not _mounted(path):
            raise OSError("Kopiemappen är inte monterad.")
        if (not path.is_dir() or path.samefile(db.data_dir()) or
                (paths["data"].is_dir() and path.samefile(paths["data"]))):
            raise OSError("Anslut en separat kopiemapp.")
    elif write:
        path.mkdir(mode=0o700, exist_ok=True)
    return path


def backup_dir():
    return str(_directory(write=True))


def check_directory():
    with FILE_LOCK:
        directory = _directory(write=True)
        with tempfile.NamedTemporaryFile(dir=directory) as probe:
            value = os.urandom(32)
            probe.write(value)
            probe.flush()
            os.fsync(probe.fileno())
            with open(probe.name, "rb") as copy:
                if copy.read() != value:
                    raise OSError("Läsprovet misslyckades.")
        return {"path": str(directory)}


def create_backup(tag="", path=None):
    with FILE_LOCK:
        return _create_backup(tag, path)


def _create_backup(tag, source, *, directory=None, reserved=None):
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    name = reserved or f"kronsynq-{ts}{('-' + tag) if tag else ''}.sqlite"
    directory = directory or backup_dir()
    path = os.path.join(directory, name)
    i = 1
    while any(os.path.lexists(path + suffix) for suffix in ("", "-wal", "-shm", "-journal")):
        if reserved:
            raise FileExistsError(name)
        name = f"kronsynq-{ts}-{tag or 'k'}{i}.sqlite"
        path = os.path.join(directory, name)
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


def create_automatic(directory, name):
    """Ett reserverat namn per försök. Visa bara färdigkontrollerade kopior."""
    if not AUTO_NAME.fullmatch(name):
        raise ValueError("Ogiltigt namn på automatisk kopia.")
    work = directory / (".prov-" + name)
    tmp = work / name
    target = directory / name
    # Efter en avbruten körning får bara den reserverade arbetsfilen städas.
    if work.is_symlink():
        raise OSError("Ogiltig arbetsmapp.")
    work.mkdir(mode=0o700, exist_ok=True)
    if os.path.lexists(tmp):
        _entry(name, work)
        tmp.unlink()
    try:
        _create_backup("", None, directory=work, reserved=name)
        if validate_file(tmp):
            raise ValueError("Kunde inte verifiera kopian.")
        if any(os.path.lexists(str(target) + suffix) for suffix in ("", "-wal", "-shm", "-journal")):
            raise FileExistsError(name)
        os.rename(tmp, target)
        return _entry(name, directory)
    finally:
        try:
            if tmp.is_file() and not tmp.is_symlink():
                tmp.unlink()
            work.rmdir()
        except OSError:
            pass


def _entry(name, directory):
    if not NAME_RE.fullmatch(name or ""):
        raise ValueError("Ogiltigt namn på säkerhetskopia")
    path = os.path.join(directory, name)
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise FileNotFoundError(name)
    return path, {"name": name, "size": st.st_size,
                  "revision": f"{st.st_dev}-{st.st_ino}-{st.st_ctime_ns}-{st.st_mtime_ns}-{st.st_size}",
                  "created": dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")}


def list_backups(source=None):
    out = []
    with FILE_LOCK:
        directory = _directory(source)
        try:
            names = os.listdir(directory)
        except FileNotFoundError:
            if directory == _locations()["data"]:
                return []
            raise
        for name in sorted(names, reverse=True):
            try:
                out.append(_entry(name, directory)[1])
            except (FileNotFoundError, ValueError):
                continue
    return out


def overview():
    locations, copies = [], []
    with FILE_LOCK:
        paths = _locations()
        active = "external" if "external" in paths else "data"
        for source, path in paths.items():
            location = dict(source=source, path=str(path), active=source == active)
            locations.append(location)
            try:
                entries = list_backups(source)
                copies.extend(dict(entry, source=source, automatic=bool(AUTO_NAME.fullmatch(entry["name"])))
                              for entry in entries)
                if source == active:
                    for entry in sorted(entries, key=lambda e: e["created"], reverse=True):
                        if not validate_file(backup_path(entry["name"], source, entry["revision"])):
                            location["verified"] = entry["created"]
                            break
                        location["warning"] = "Den senaste kopian kunde inte verifieras."
            except (OSError, ValueError, OverflowError):
                location["error"] = "Kan inte läsa mappen. Kontrollera monteringen och behörigheterna."
    copies.sort(key=lambda entry: entry["created"], reverse=True)
    return {"locations": locations, "backups": copies}


def backup_path(name, source=None, revision=None):
    path, entry = _entry(name, _directory(source))
    if revision is not None and revision != entry["revision"]:
        raise ValueError("Kopian har ändrats. Ladda om listan och kontrollera filen.")
    return path


def delete_backup(name, revision, source=None):
    with FILE_LOCK:
        path, entry = _entry(name, _directory(source))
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
        c = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                return "Databasen är skadad (integrity_check)."
            meta = dict(c.execute("SELECT key, value FROM meta").fetchall())
            if meta.get("app") != db.APP_ID:
                return "Filen är inte en säkerhetskopia från KronSynq."
            version = int(meta.get("schema_version", "0"))
            if version < 1:
                return "Säkerhetskopian saknar giltig schemaversion."
            if version > db.SCHEMA_VERSION:
                return "Säkerhetskopian är från en nyare version."
            if c.execute("PRAGMA foreign_key_check").fetchone():
                return "Säkerhetskopian innehåller en bruten databaskoppling."
            if not c.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
                return "Säkerhetskopian saknar användare."
            if version >= 4:
                c.execute("SELECT id, year, month, source, target, amount FROM account_transfers LIMIT 1")
            for t in ("months", "items", "accounts"):
                c.execute(f"SELECT COUNT(*) FROM {t}")
        finally:
            c.close()
    except (sqlite3.DatabaseError, ValueError, TypeError):
        return "Kunde inte läsa säkerhetskopians databas."
    return None


def _check_schema(source, active):
    """En fil med rätt versionsnummer kan ändå sakna tabeller eller kolumner."""
    for (name,) in active.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        def columns(conn):
            return {r[0] for r in conn.execute("SELECT name FROM pragma_table_info(?)", (name,))}
        if not columns(active) <= columns(source):
            raise ValueError("Säkerhetskopian saknar uppgifter som krävs för återställning.")


def _summary(conn):
    months = conn.execute("SELECT COUNT(*), MIN(year), MAX(year) FROM months").fetchone()
    return dict(months=months[0], first=months[1], last=months[2],
                items=conn.execute("SELECT COUNT(*) FROM items").fetchone()[0],
                accounts=conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0],
                transfers=conn.execute("SELECT COUNT(*) FROM account_transfers").fetchone()[0],
                debts=conn.execute("SELECT COUNT(*) FROM debts").fetchone()[0])


def restore_from_path(path, *, preview=False, expected=None):
    """Migrera och kontrollera i en arbetskopia. Enda ändringen i drift är SQLite:s atomära kopiering."""
    lock = nullcontext() if preview else db.WRITE_LOCK
    with lock, FILE_LOCK, tempfile.TemporaryDirectory(dir=db.data_dir(), ignore_cleanup_errors=True) as work:
        err = validate_file(path)
        if err:
            raise ValueError(err)
        stage = os.path.join(work, "prov.sqlite")
        try:
            uri = Path(path).resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as src, closing(db.connect(stage)) as dest:
                src.backup(dest)
            # Bind bekräftelsen till exakt den SQLite-ögonblicksbild som migreras.
            with open(stage, "rb") as f:
                token = hashlib.file_digest(f, "sha256").hexdigest()
            if expected is not None and token != expected:
                raise ValueError("Kopian har ändrats. Granska den på nytt.")
            db.init_db(stage, disposable=True)
            with closing(db.connect(stage)) as candidate, closing(db.connect()) as active:
                _check_schema(candidate, active)
                candidate.execute("DELETE FROM sessions")
                err = validate_file(stage)
                if err:
                    raise ValueError(err)
                if preview:
                    active.execute("BEGIN")
                    return {"token": token, "current": _summary(active), "copy": _summary(candidate)}
                pre = create_backup("foreaterstallning")
                if validate_file(backup_path(pre)):
                    raise ValueError("Kunde inte verifiera kopian av nuvarande data. Återställningen avbröts.")
                # Inga fler migreringar eller skrivningar efter detta steg.
                # Vid kopieringsfel rullar SQLite tillbaka hela måltransaktionen.
                candidate.backup(active)
        except sqlite3.DatabaseError as exc:
            raise ValueError("Kunde inte återställa säkerhetskopian. Nuvarande data har behållits.") from exc
        return pre


def restore_from_bytes(data, *, preview=False, expected=None):
    if not data:
        raise ValueError("Filen är tom. Välj en säkerhetskopia.")
    if len(data) > MAX_BACKUP:
        raise ValueError("Filen är för stor. Högst 200 MiB.")
    fd, tmp = tempfile.mkstemp(suffix=".sqlite", dir=db.data_dir())
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return restore_from_path(tmp, preview=preview, expected=expected)
    finally:
        for suf in ("", "-wal", "-shm"):
            try:
                os.remove(tmp + suf)
            except OSError:
                pass
