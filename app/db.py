"""SQLite-databas: schema, anslutning och hjälpfunktioner."""
import os
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager, nullcontext

SCHEMA_VERSION = 4
APP_ID = "kronsynq"
WRITE_LOCK = threading.RLock()

SUBSCRIPTIONS = """CREATE TABLE {table}(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT DEFAULT '',
  cycle TEXT NOT NULL CHECK(cycle IN ('month','quarter','halfyear','year','once','lifetime')),
  start_date TEXT NOT NULL, end_date TEXT, cancelled_on TEXT, notice_days INTEGER DEFAULT 0,
  method TEXT DEFAULT 'kort', note TEXT DEFAULT '', kind TEXT DEFAULT 'card_sub')"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL,
  created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, csrf TEXT NOT NULL,
  created INTEGER NOT NULL, last_seen INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS accounts(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('bank','savings','child_savings','reserve')),
  purpose TEXT DEFAULT '',            -- reserv: transport / tax / other
  owner TEXT DEFAULT '',
  opening INTEGER,                     -- NULL = okänt ingångssaldo
  opening_year INTEGER, opening_month INTEGER,
  goal INTEGER, goal_date TEXT, note TEXT DEFAULT '', archived INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS investment_values(
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  valued_on TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>=0),
  PRIMARY KEY(account_id,valued_on));

CREATE TABLE IF NOT EXISTS debts(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'loan' CHECK(kind IN ('loan','credit','internal')),
  lender TEXT DEFAULT '', rate_bp INTEGER DEFAULT 0,
  opening INTEGER, opening_year INTEGER, opening_month INTEGER,
  note TEXT DEFAULT '', archived INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS debt_balances(
  id INTEGER PRIMARY KEY, debt_id INTEGER NOT NULL REFERENCES debts(id) ON DELETE CASCADE,
  year INTEGER NOT NULL, month INTEGER NOT NULL, balance INTEGER NOT NULL,
  source_ref TEXT, import_batch INTEGER, UNIQUE(debt_id, year, month));

CREATE TABLE IF NOT EXISTS months(
  id INTEGER PRIMARY KEY, year INTEGER NOT NULL, month INTEGER NOT NULL CHECK(month BETWEEN 1 AND 12),
  gross INTEGER DEFAULT 0, living_budget INTEGER DEFAULT 0, note TEXT DEFAULT '',
  import_batch INTEGER, UNIQUE(year, month));

CREATE TABLE IF NOT EXISTS account_transfers(
  id TEXT PRIMARY KEY NOT NULL, year INTEGER NOT NULL, month INTEGER NOT NULL,
  source INTEGER NOT NULL REFERENCES accounts(id), target INTEGER NOT NULL REFERENCES accounts(id),
  amount INTEGER NOT NULL CHECK(amount>0), CHECK(source<>target),
  FOREIGN KEY(year,month) REFERENCES months(year,month));
CREATE INDEX IF NOT EXISTS transfers_period ON account_transfers(year,month);

CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY, month_id INTEGER NOT NULL REFERENCES months(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, label TEXT NOT NULL DEFAULT '', category TEXT DEFAULT '',
  budget INTEGER NOT NULL DEFAULT 0, actual INTEGER, paid INTEGER NOT NULL DEFAULT 0,
  due_date TEXT, anchor_day INTEGER, pay_day INTEGER, method TEXT DEFAULT '', note TEXT DEFAULT '',
  recurring INTEGER NOT NULL DEFAULT 1, marker TEXT DEFAULT '', source_ref TEXT DEFAULT '',
  account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
  debt_id INTEGER REFERENCES debts(id) ON DELETE SET NULL,
  subscription_id INTEGER REFERENCES subscriptions(id) ON DELETE SET NULL,
  amort INTEGER, interest INTEGER, ack INTEGER NOT NULL DEFAULT 0,
  orig_amount INTEGER, orig_currency TEXT, fx_rate_id INTEGER,
  series_key TEXT, sort INTEGER DEFAULT 0, import_batch INTEGER,
  created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS items_month ON items(month_id);
CREATE INDEX IF NOT EXISTS items_series ON items(series_key);

""" + SUBSCRIPTIONS.format(table="IF NOT EXISTS subscriptions") + """;
CREATE TABLE IF NOT EXISTS sub_prices(
  id INTEGER PRIMARY KEY, sub_id INTEGER NOT NULL REFERENCES subscriptions(id) ON DELETE CASCADE,
  valid_from TEXT NOT NULL, amount INTEGER NOT NULL, currency TEXT NOT NULL DEFAULT 'SEK',
  UNIQUE(sub_id, valid_from));

CREATE TABLE IF NOT EXISTS fx_rates(
  id INTEGER PRIMARY KEY, currency TEXT NOT NULL, date TEXT NOT NULL,
  rate_micro INTEGER NOT NULL,          -- SEK per 1 enhet * 1 000 000
  source TEXT NOT NULL DEFAULT 'manual', locked INTEGER NOT NULL DEFAULT 0,
  UNIQUE(currency, date));

CREATE TABLE IF NOT EXISTS calcs(
  id INTEGER PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL,
  params TEXT NOT NULL DEFAULT '{}', updated TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS import_batches(
  id INTEGER PRIMARY KEY, file_sha256 TEXT NOT NULL, filename TEXT, year INTEGER,
  created TEXT DEFAULT CURRENT_TIMESTAMP, undone INTEGER NOT NULL DEFAULT 0,
  snapshot TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS supplementary_sheets(
  id INTEGER PRIMARY KEY, import_batch INTEGER REFERENCES import_batches(id) ON DELETE CASCADE,
  name TEXT NOT NULL, cells TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reserve_checks(
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  year INTEGER NOT NULL, month INTEGER NOT NULL, balance INTEGER NOT NULL,
  PRIMARY KEY(account_id,year,month));
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP, action TEXT, detail TEXT);

-- Status hör till månadens id. Ta bort valet i samma transaktion som
-- underlaget ändras, även vid kopiering, ångra och Excel-import.
CREATE TRIGGER IF NOT EXISTS status_delete_month AFTER DELETE ON months BEGIN
  DELETE FROM meta WHERE key='month-status-'||OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS status_edit_month AFTER UPDATE OF gross,living_budget,note ON months
WHEN OLD.gross IS NOT NEW.gross OR OLD.living_budget IS NOT NEW.living_budget OR OLD.note IS NOT NEW.note BEGIN
  DELETE FROM meta WHERE key='month-status-'||OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS status_new_item AFTER INSERT ON items BEGIN
  DELETE FROM meta WHERE key='month-status-'||NEW.month_id;
END;
CREATE TRIGGER IF NOT EXISTS status_delete_item AFTER DELETE ON items BEGIN
  DELETE FROM meta WHERE key='month-status-'||OLD.month_id;
END;
CREATE TRIGGER IF NOT EXISTS status_edit_item AFTER UPDATE ON items
WHEN OLD.budget IS NOT NEW.budget OR OLD.actual IS NOT NEW.actual OR OLD.paid IS NOT NEW.paid
  OR OLD.kind IS NOT NEW.kind OR OLD.label IS NOT NEW.label OR OLD.method IS NOT NEW.method
  OR OLD.due_date IS NOT NEW.due_date OR OLD.pay_day IS NOT NEW.pay_day OR OLD.note IS NOT NEW.note
  OR OLD.amort IS NOT NEW.amort OR OLD.interest IS NOT NEW.interest OR OLD.account_id IS NOT NEW.account_id
  OR OLD.debt_id IS NOT NEW.debt_id OR OLD.month_id IS NOT NEW.month_id BEGIN
  DELETE FROM meta WHERE key IN ('month-status-'||OLD.month_id, 'month-status-'||NEW.month_id);
END;
"""

DEFAULT_SETTINGS = {
    "fx_fallback_EUR": "11500000",
    "fx_fallback_USD": "10500000",
    "fx_fallback_GBP": "13500000",
    "fx_input_enabled": "1",
    "fx_auto_enabled": "0",
    "fx_auto_url": "",
    "weeks_per_month": "4",
    "notify_ha_enabled": "0", "notify_ha_url": "", "notify_ha_entity": "notify.mobilen",
    "notify_tg_enabled": "0", "notify_tg_chat": "",
    "notify_days_before": "3",
}


def data_dir():
    d = os.environ.get("DATA_DIR") or os.path.join(os.getcwd(), "data")
    os.makedirs(d, exist_ok=True)
    return d


def db_path():
    return os.path.join(data_dir(), "kronsynq.sqlite")


def connect(path=None):
    conn = sqlite3.connect(path or db_path(), timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def init_db(path=None, *, disposable=False):
    # Arbetskopian är privat. Ta aldrig driftens skrivlås under kopiemappens lås.
    if disposable and (not path or os.path.realpath(path) == os.path.realpath(db_path())):
        raise ValueError("En separat arbetskopia krävs.")
    with nullcontext() if disposable else WRITE_LOCK:
        conn = connect(path)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            has_meta = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
            version = int(dict(conn.execute("SELECT key,value FROM meta WHERE key='schema_version'")).get("schema_version","0")) if has_meta else 0
            if version > SCHEMA_VERSION:
                raise ValueError("Databasen kräver en nyare version av KronSynq.")
            upgrade = 0 < version < 3
            # Valfria kolumner som äldre versioner inte läser.
            columns = {t: {r["name"] for r in conn.execute(f"PRAGMA table_info({t})")}
                       for t in ("items", "subscriptions")}
            add_anchor = "anchor_day" not in columns["subscriptions"]
            group_tables = [t for t, names in columns.items() if "payment_group" not in names]
            if version and not disposable and (version < SCHEMA_VERSION or add_anchor or group_tables):
                from . import backup
                tag = "foreschema4" if version < SCHEMA_VERSION else "foredebiteringsdag" if add_anchor else "forebetalgrupper"
                name = backup.create_backup(tag, path=path)
                if version >= 3 and conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                    if backup.validate_file(backup.backup_path(name)):
                        raise ValueError("Kunde inte verifiera kopian före uppgradering.")
            if upgrade:
                # Byt CHECK-villkoret utan att ON DELETE tar bort priser eller länkar.
                # Denna anslutning används enbart vid uppstart och stängs nedan.
                conn.execute("PRAGMA foreign_keys=OFF")
            conn.executescript(SCHEMA)
            with _transaction(conn):
                conn.execute("INSERT OR IGNORE INTO meta VALUES('app', ?)", (APP_ID,))
                if version < 2:
                    conn.execute("ALTER TABLE accounts ADD COLUMN separate INTEGER NOT NULL DEFAULT 0")
                    conn.execute("ALTER TABLE accounts ADD COLUMN budget_only INTEGER NOT NULL DEFAULT 0")
                    conn.execute("ALTER TABLE accounts ADD COLUMN annual_cost INTEGER")
                    conn.execute("ALTER TABLE items ADD COLUMN budget_fx TEXT")
                    conn.execute("ALTER TABLE items ADD COLUMN actual_fx TEXT")
                    conn.execute("ALTER TABLE items ADD COLUMN payment_class TEXT")
                    conn.execute("UPDATE accounts SET separate=1 WHERE kind='reserve' AND purpose='tax'")
                    conn.execute("UPDATE accounts SET name='Fordonsskatt & linser' WHERE kind='reserve' AND purpose='tax' AND name='Fordonsskatt'")
                if upgrade:
                    conn.execute(SUBSCRIPTIONS.format(table="subscriptions_new"))
                    for extra, field_type in (("anchor_day", "INTEGER"), ("payment_group", "TEXT")):
                        if extra in columns["subscriptions"]:
                            conn.execute(f"ALTER TABLE subscriptions_new ADD COLUMN {extra} {field_type}")
                    names = ",".join(r["name"] for r in conn.execute("PRAGMA table_info(subscriptions_new)"))
                    conn.execute(f"INSERT INTO subscriptions_new SELECT {names} FROM subscriptions")
                    conn.execute("DROP TABLE subscriptions")
                    conn.execute("ALTER TABLE subscriptions_new RENAME TO subscriptions")
                    if conn.execute("PRAGMA foreign_key_check").fetchone():
                        raise ValueError("Avbröt uppgradering på grund av en bruten databaskoppling.")
                if add_anchor:
                    # Ursprunglig debiteringsdag när ett schema börjar i en kortare månad. NULL = startdagen.
                    conn.execute("ALTER TABLE subscriptions ADD COLUMN anchor_day INTEGER")
                for table in group_tables:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN payment_group TEXT")
                if version < SCHEMA_VERSION:
                    conn.execute("INSERT OR REPLACE INTO meta VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))
                # Äldre versioner lät odaterade saldon börja vid första registrerade
                # perioden. Frys den gränsen utan att ändra konton eller belopp.
                for table in ("accounts", "debts"):
                    period = conn.execute(
                        "SELECT year, month FROM months " +
                        ("UNION SELECT year, month FROM debt_balances " if table == "debts" else "") +
                        "ORDER BY year, month LIMIT 1").fetchone()
                    if period:
                        conn.execute(
                            f"INSERT OR IGNORE INTO meta(key,value) SELECT ? || id, ? FROM {table} "
                            "WHERE opening IS NOT NULL AND (opening_year IS NULL OR opening_month IS NULL)",
                            ("legacy-start-" + table + "-", f"{period[0]}-{period[1]:02d}"))
                # Egen utlösare även för äldre databaser som redan har status_edit_item.
                conn.execute("""CREATE TRIGGER IF NOT EXISTS status_payment_class
                    AFTER UPDATE OF payment_class ON items
                    WHEN OLD.payment_class IS NOT NEW.payment_class BEGIN
                      DELETE FROM meta WHERE key='month-status-'||NEW.month_id;
                    END""")
                mark_calc_ids(conn)
                mark_series_ids(conn, "sub")
                for k, v in DEFAULT_SETTINGS.items():
                    conn.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))
                if not conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
                    conn.execute("INSERT INTO accounts(name, kind) VALUES('Lönekonto','bank')")
                    conn.execute("INSERT INTO accounts(name, kind, purpose) VALUES('Transportreserv','reserve','transport')")
                    conn.execute("INSERT INTO accounts(name, kind, purpose, separate) VALUES('Fordonsskatt & linser','reserve','tax',1)")
        finally:
            conn.close()


@contextmanager
def tx(conn):
    """Skrivtransaktion med processlås (en skrivare i taget)."""
    with WRITE_LOCK, _transaction(conn):
        yield conn


@contextmanager
def _transaction(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def new_series():
    return uuid.uuid4().hex[:16]


def forget_account(conn, aid):
    """Numret kan återanvändas. Lämna inga roller eller arkiveringsår till nästa konto. Rensa bara vid borttagning eller när numret precis tilldelats på nytt."""
    conn.execute("DELETE FROM meta WHERE key IN (?,?) OR (key LIKE 'payroll-from-%' AND value=?)",
                 (f"secondary-bank-{aid}", f"archived-accounts-{aid}", str(aid)))


def mark_calc_ids(conn):
    return mark_series_ids(conn, "calc")


def mark_series_ids(conn, prefix):
    """Skydda serienummer som finns i bokningar, ångerhistorik eller importögonblicksbilder."""
    table = {"calc": "calcs", "sub": "subscriptions"}[prefix]
    marker = prefix + "-last-id"
    last = conn.execute(f"SELECT COALESCE(MAX(id),0) FROM {table}").fetchone()[0]
    saved = conn.execute("SELECT value FROM meta WHERE key=?", (marker,)).fetchone()
    last = max(last, int(saved[0]) if saved else 0)
    pattern = prefix + "-%"
    for (key,) in conn.execute("SELECT DISTINCT series_key FROM items WHERE series_key LIKE ?", (pattern,)):
        if match := re.fullmatch(prefix + r"-([0-9]{1,9})", key):
            last = max(last, int(match[1]))
    # Ett ångersteg kan ligga som text inuti ett annat och har då extra omvända snedstreck.
    for (text,) in conn.execute("SELECT value FROM meta WHERE value LIKE ? UNION ALL "
                                "SELECT snapshot FROM import_batches WHERE snapshot LIKE ?", ("%" + pattern,) * 2):
        for number in re.findall(r'series_key\\*": *\\*"' + prefix + r'-([0-9]{1,9})\\*"', text):
            last = max(last, int(number))
    conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (marker, str(last)))
    return last


def new_subscription_id(conn):
    number = mark_series_ids(conn, "sub") + 1
    conn.execute("UPDATE meta SET value=? WHERE key='sub-last-id'", (str(number),))
    return number


def new_calc_id(conn):
    """Nytt kalkylnummer i pågående skrivtransaktion. SQLite kan annars återanvända det senast borttagna."""
    number = mark_calc_ids(conn) + 1
    conn.execute("UPDATE meta SET value=? WHERE key='calc-last-id'", (str(number),))
    return number


def get_setting(conn, key, default=None):
    r = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def rows(cur):
    return [dict(r) for r in cur]


def audit(conn, action, detail=""):
    conn.execute("INSERT INTO audit(action, detail) VALUES(?,?)", (action, str(detail)[:2000]))


def reserve_id(conn, purpose):
    r = conn.execute("SELECT id FROM accounts WHERE kind='reserve' AND purpose=? AND archived=0 ORDER BY id LIMIT 1",
                     (purpose,)).fetchone()
    return r["id"] if r else None


def get_or_create_month(conn, year, month):
    r = conn.execute("SELECT id FROM months WHERE year=? AND month=?", (year, month)).fetchone()
    if r:
        return r["id"], False
    cur = conn.execute("INSERT INTO months(year, month) VALUES(?,?)", (year, month))
    return cur.lastrowid, True
