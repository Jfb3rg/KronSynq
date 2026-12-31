"""KronSynq – webbserver (stdlib) med JSON-API och statiska filer."""
from contextlib import closing, contextmanager
import datetime as dt
from pathlib import Path
import json
import mimetypes
import os
import re
import secrets
import signal
import sqlite3
import sys
import threading
import time
import traceback
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import schedule_review
from . import reserves, fx_quote, planning, forward, history, backup, backup_schedule, calc, db, notify, security, subs, xlsx_export, xlsx_import

from .xlsx_util import clean_text

VERSION = "1.0.10"
STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
COOKIE = "kronsynq_dev" if os.getenv("CHANNEL", "dev") == "dev" else "kronsynq"
MAX_JSON = 1024 * 1024
MAX_UPLOAD = 20 * 1024 * 1024
IMPORT_TTL = 1800
_imports = {}
_imports_lock = threading.Lock()
AUTO_FX_FETCHER = None  # ersätts i tester, vid valutainmatning används fx_input_enabled


class ApiError(Exception):
    def __init__(self, status, msg, extra=None):
        super().__init__(msg)
        self.status, self.msg, self.extra = status, msg, extra or {}


class Raw:
    def __init__(self, body, ctype, filename=None, status=200, headers=None):
        self.headers = headers or {}
        self.body, self.ctype, self.filename, self.status = body, ctype, filename, status


ROUTES = []


def route(method, pattern, auth=True):
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn, auth))
        return fn
    return deco


# ---------- validering ----------

def v_int(v, name, lo=-10**14, hi=10**14, null=False):
    if v is None and null:
        return None
    if isinstance(v, bool) or not isinstance(v, int):
        raise ApiError(400, f"{name} måste vara ett heltal (ören)")
    if not lo <= v <= hi:
        raise ApiError(400, f"{name} är utanför tillåtet intervall")
    return v


def v_str(v, name, maxlen=200, null=False):
    if v is None:
        if null:
            return None
        v = ""
    if not isinstance(v, str):
        raise ApiError(400, f"{name} måste vara text")
    if clean_text(v) != v:
        raise ApiError(400, f"{name} innehåller ett ogiltigt osynligt tecken. Skriv om texten.")
    v = v.strip()
    if len(v) > maxlen:
        raise ApiError(400, f"{name} är för lång")
    return v


def v_date(v, name, null=True):
    if v in (None, ""):
        if null:
            return None
        raise ApiError(400, f"{name} saknas")
    try:
        return dt.date.fromisoformat(str(v)).isoformat()
    except ValueError:
        raise ApiError(400, f"{name} måste vara ett datum ÅÅÅÅ-MM-DD")


def query_date(req, key, default=None):
    if key not in req.query:
        return default
    raw = req.query[key]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        raise ApiError(400, "Ange ett datum som ÅÅÅÅ-MM-DD.")
    date = dt.date.fromisoformat(v_date(raw, "Datum", null=False))
    v_ym(date.year, date.month)
    return date


def v_ym(y, m):
    try:
        y, m = int(y), int(m)
    except (TypeError, ValueError):
        raise ApiError(400, "Ogiltig månad")
    if not (1900 <= y <= 2200 and 1 <= m <= 12):
        raise ApiError(400, "Ogiltig månad")
    return y, m


ITEM_FIELDS = {
    "kind": lambda v: v if v in calc.ALL_KINDS else (_ for _ in ()).throw(ApiError(400, "Ogiltig posttyp")),
    "label": lambda v: v_str(v, "Benämning", 120),
    "category": lambda v: v_str(v, "Kategori", 60),
    "payment_group": lambda v: v_str(v, "Flik för konto eller kort", 40) or None,
    "budget": lambda v: v_int(v, "Budget"),
    "actual": lambda v: v_int(v, "Utfall", null=True),
    "paid": lambda v: 1 if v else 0,
    "due_date": lambda v: v_date(v, "Förfallodatum"),
    "pay_day": lambda v: None if v in (None, "") else v_int(v, "Utbetalningsdag", 1, 31),
    "method": lambda v: v if v in calc.METHODS else (_ for _ in ()).throw(ApiError(400, "Ogiltigt betalningssätt")),
    "note": lambda v: v_str(v, "Anteckning", 1000),
    "recurring": lambda v: 1 if v else 0,
    "payment_class": lambda v: v if v in ("tax","lenses",None) else (_ for _ in ()).throw(ApiError(400,"Välj skatt eller linser.")),
    "marker": lambda v: v_str(v, "Symbol", 10),
    "account_id": lambda v: v_int(v, "Konto", 1, 10**9, null=True),
    "debt_id": lambda v: v_int(v, "Skuld", 1, 10**9, null=True),
    "amort": lambda v: v_int(v, "Amortering", 0, null=True),
    "interest": lambda v: v_int(v, "Ränta", 0, null=True),
    "ack": lambda v: 1 if v else 0,
    "sort": lambda v: v_int(v, "Sortering", -10**6, 10**6),
}


def clean(fields, data):
    out = {}
    for k, v in data.items():
        if k in fields:
            out[k] = fields[k](v)
    return out


def recheck_session(req):
    # Anropet kan ha fått vänta på en återställning eller ett lösenordsbyte.
    if getattr(req, "session", None) and not security.get_session(req.conn, req.token, touch=False):
        raise ApiError(401, "Sessionen har avslutats. Logga in igen.")


@contextmanager
def request_tx(req):
    with db.tx(req.conn):
        recheck_session(req)
        yield


# ---------- auth ----------

def health():
    """Läs aktiv ekonomi utan att skapa en tom databas eller röra kopiemappen."""
    try:
        path = Path(os.getenv("DATA_DIR") or "data") / "kronsynq.sqlite"
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            meta = dict(conn.execute("SELECT key,value FROM meta WHERE key IN ('app','schema_version')"))
            if meta != {"app": db.APP_ID, "schema_version": str(db.SCHEMA_VERSION)}:
                return False
            for table, columns in (("users", "id,username"), ("sessions", "user_id"),
                                   ("months", "id,year,month"), ("items", "month_id,budget"),
                                   ("accounts", "id,kind"), ("debts", "id,opening"),
                                   ("settings", "key,value"), ("debt_balances", "balance"),
                                   ("subscriptions", "anchor_day"), ("calcs", "params"),
                                   ("sub_prices", "sub_id,amount"), ("fx_rates", "rate_micro"),
                                   ("investment_values", "account_id,amount"), ("reserve_checks", "balance"),
                                   ("import_batches", "id,year"), ("supplementary_sheets", "id"),
                                   ("account_transfers", "id,year,month,source,target,amount"), ("audit", "id")):
                conn.execute(f"SELECT {columns} FROM {table} LIMIT 1").fetchone()
        return True
    except (sqlite3.Error, OSError, RuntimeError):
        return False


@route("GET", "/api/state", auth=False)
def state(req):
    n = req.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    s = req.session
    return {"version": VERSION, "needs_setup": n == 0, "logged_in": bool(s), "username": s["username"] if s else None,
            "csrf": s["csrf"] if s else None}


@route("POST", "/api/setup", auth=False)
def setup(req):
    d = req.json()
    user = v_str(d.get("username"), "Användarnamn", 60)
    pw = d.get("password") or ""
    if not re.fullmatch(r"[\w.@-]{3,60}", user):
        raise ApiError(400, "Användarnamnet ska vara 3–60 tecken (bokstäver, siffror, . _ @ -).")
    err = security.validate_new_password(pw, user)
    if err:
        raise ApiError(400, err)
    h = security.hash_password(pw)
    with request_tx(req):
        if req.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            raise ApiError(409, "Kontot är redan skapat.")
        uid = req.conn.execute("INSERT INTO users(username, pw_hash) VALUES(?,?)", (user, h)).lastrowid
        token, csrf = security.create_session(req.conn, uid)
        db.audit(req.conn, "setup", user)
    req.set_cookie(token)
    return {"ok": True, "csrf": csrf, "username": user}


@route("POST", "/api/login", auth=False)
def login(req):
    ip = req.client_address[0]
    wait = security.login_delay(ip)
    if wait:
        raise ApiError(429, f"För många försök. Vänta {wait} sekunder.")
    d = req.json()
    user = str(d.get("username") or "")[:60]
    pw = str(d.get("password") or "")[:256]
    r = req.conn.execute("SELECT * FROM users WHERE username=?", (user,)).fetchone()
    if not r or not security.verify_password(pw, r["pw_hash"]):
        security.register_failure(ip)
        raise ApiError(401, "Fel användarnamn eller lösenord.")
    security.register_success(ip)
    with db.tx(req.conn):
        if not req.conn.execute("SELECT 1 FROM users WHERE id=? AND username=? AND pw_hash=?",
                                (r["id"], user, r["pw_hash"])).fetchone():
            raise ApiError(401, "Inloggningsuppgifterna har ändrats. Logga in igen.")
        token, csrf = security.create_session(req.conn, r["id"])
    req.set_cookie(token)
    return {"ok": True, "csrf": csrf, "username": r["username"]}


@route("POST", "/api/logout")
def logout(req):
    with request_tx(req):
        security.delete_session(req.conn, req.token)
    req.set_cookie("", clear=True)
    return {"ok": True}


@route("POST", "/api/password")
def change_password(req):
    d = req.json()
    r = req.conn.execute("SELECT * FROM users WHERE id=?", (req.session["user_id"],)).fetchone()
    if not security.verify_password(str(d.get("current") or ""), r["pw_hash"]):
        raise ApiError(403, "Nuvarande lösenord är fel.")
    err = security.validate_new_password(d.get("new") or "", r["username"])
    if err:
        raise ApiError(400, err)
    with request_tx(req):
        if not req.conn.execute("SELECT 1 FROM users WHERE id=? AND pw_hash=?", (r["id"], r["pw_hash"])).fetchone():
            raise ApiError(409, "Lösenordet har ändrats. Försök igen.")
        req.conn.execute("UPDATE users SET pw_hash=? WHERE id=?", (security.hash_password(d["new"]), r["id"]))
        req.conn.execute("DELETE FROM sessions WHERE user_id=? AND token_hash<>?",
                         (r["id"], security._th(req.token)))
    return {"ok": True}


def require_password(req, pw):
    r = req.conn.execute("SELECT pw_hash FROM users WHERE id=?", (req.session["user_id"],)).fetchone()
    if not security.verify_password(str(pw or ""), r["pw_hash"]):
        raise ApiError(403, "Lösenordet är fel.")


# ---------- månader & poster ----------

@route("GET", "/api/years")
def years(req):
    ys = [r[0] for r in req.conn.execute("SELECT DISTINCT year FROM months ORDER BY year")]
    return {"years": ys, "today": dt.date.today().isoformat()}


@route("GET", "/api/months")
def months_list(req):
    out = [dict(r) for r in req.conn.execute(
        "SELECT mo.year, mo.month, COUNT(i.id) items FROM months mo LEFT JOIN items i ON i.month_id=mo.id "
        "GROUP BY mo.id ORDER BY mo.year, mo.month")]
    return {"months": out}


def investment_labels():
    """Lokala namn från äldre Excel-blad utan fält för kontotyp."""
    try:
        with open(os.path.join(db.data_dir(), "isk-namn.txt"), encoding="utf-8") as source:
            return {planning.contract_name(line) for line in source if line.strip()}
    except (OSError, UnicodeError):
        return set()


def is_investment(row, accounts, labels):
    if row["kind"] != "savings_transfer":
        return False
    if row["account_id"] is not None:
        return any(a["id"] == row["account_id"] and a["purpose"] == "isk" for a in accounts)
    return planning.contract_name(row["label"]) in labels


def checked_record(req, table, key):
    """Jämför den lästa raden med vad som faktiskt ska ändras, i samma skrivtransaktion."""
    row = req.conn.execute(f"SELECT * FROM {table} WHERE id=?", (key,)).fetchone()
    if not row:
        raise ApiError(404, "Uppgiften har tagits bort. Ladda om sidan.")
    if table == "subscriptions":
        prices = db.rows(req.conn.execute("SELECT * FROM sub_prices WHERE sub_id=? ORDER BY valid_from", (key,)))
        revision = planning.digest((dict(row), prices))
    else:
        revision = planning.digest(dict(row))
    if req.headers.get("If-Match") != f'"{revision}"':
        raise ApiError(409, "Uppgifterna har ändrats. Ladda om sidan och kontrollera dem innan du sparar.")
    return row


def payment_tab(row):
    """Ett eget fliknamn är bara en etikett. Betalsätt och bokföring ändras aldrig."""
    if row.get("payment_group"):
        return "name:" + row["payment_group"].casefold()
    return "method:" + (row.get("method") or ("autogiro" if row.get("kind") == "autogiro" else ""))


def month_payload(conn, y, m):
    mo, items, s = calc.month_summary(conn, y, m)
    states, revision = planning.month_progress(conn, y, m, mo, items)
    accounts = [dict(r) for r in conn.execute("SELECT * FROM accounts ORDER BY kind, id")
                if calc.visible_in_year(conn, r, y)]
    for a in accounts:
        a["revision"] = planning.digest(a)
        a["structure_locked"] = account_locked(conn, a)
        a["archived"] = calc.archived_in_year(conn, a, y)
    debts = [dict(id=r["id"], name=r["name"], kind=r["kind"],
                  archived=calc.archived_in_year(conn, r, y, debt=True)) for r in conn.execute("SELECT * FROM debts ORDER BY id")
             if calc.visible_in_year(conn, r, y, debt=True)]
    ym = y * 12 + m - 1
    prev_y, prev_m = divmod(ym - 1, 12)
    next_y, next_m = divmod(ym + 1, 12)
    exists = {(r[0], r[1]) for r in conn.execute("SELECT year, month FROM months")}
    latest_before = conn.execute("SELECT year, month FROM months WHERE year*12+month-1 < ? "
                                 "ORDER BY year DESC, month DESC LIMIT 1", (ym,)).fetchone()
    labels = investment_labels()
    restart = restart_candidates(conn, y, m, mo, items)
    tab_totals = {}
    for entry in restart:
        entry["payment_tab"] = payment_tab(entry)
    schedules = item_schedules(conn, y, m)
    today = calc.iso_today()
    payroll = calc.payroll_id(conn, y, calc.accounts_by_id(conn))
    for i in items:
        if payroll and i["kind"] == "savings_transfer" and i["account_id"] == payroll:
            s["warnings"].append(dict(type="same_account", item_id=i["id"],
                                      text=f'{i["label"]} går till lönekontot självt. Kontrollera sparandet. '
                                           'Raden minskar saldot tills du rättar den.'))
        # Samma råa rad som i _item_month, före härledda fält och JSON-avkodning.
        i["revision"] = planning.digest(dict(i, year=y, month=m))
        if i["kind"] == "card_sub" or i["subscription_id"]:
            i["period"] = item_period(conn, i, schedules)
            tab = i["payment_tab"] = payment_tab(i)
            tab_totals[tab] = tab_totals.get(tab, 0) + calc.eff(i)
        i["eff"] = calc.eff(i)
        i["forward"] = forward.supported(i)
        i["idle_subscription"] = calc.idle_subscription(i)
        i["debit_status"] = calc.debit_status(i, mo, today)
        if i["debit_status"] == "pending":
            i["debit_on"] = max(i["due_date"] or "", f"{y:04d}-{m:02d}-01")
        i["payment_state"] = calc.payment_state(i, i["debit_status"])
        i["overdue"] = bool(i["payment_state"] == "unpaid" and i["due_date"] and i["due_date"] < today)
        i["investment"] = is_investment(i, accounts, labels)
        i["display_kind"] = calc.display_kind(i)
        i["credit_purchase"] = calc.is_credit_purchase(i)
        for key in ("budget_fx","actual_fx"):
            if i[key]:
                i[key] = json.loads(i[key])
        i["lens_candidate"] = (i["kind"]=="bill" and (i.get("source_ref") or "").upper().endswith("!H15")
                               and calc.payment_class(i)=="lenses")
        if i["kind"]=="reserve_payment":
            i["payment_class"] = calc.payment_class(i)
    for a in accounts:
        a["simple_transport"] = calc.simple_transport(conn, a, (y, m))
        if mo and a["kind"]=="reserve" and not a["simple_transport"]:
            a["overview"] = reserves.overview(conn,a,y,m)
    undo = planning.undo_preview(conn, (y, m))
    midnight = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time())
    return {"year": y, "month": m, "today": today, "next_day": int(midnight.timestamp()), "exists": bool(mo), "data": mo, "items": items, "summary": s, "restart": restart,
            "tab_totals": tab_totals,
            "has_schedules": bool(conn.execute("SELECT 1 FROM subscriptions LIMIT 1").fetchone()),
            "accounts": accounts, "debts": debts,
            "last_change": history.summary(conn, (y, m)),
            "clear": clear_state(conn, (y, m), revision) if mo else None,
            "can_undo": bool(undo), "year_copy": bool(undo and undo["batch"]), "undo_copy": undo,
            "available": sorted(exists), "month_states": states, "status_revision": revision,
            "prev": {"year": prev_y, "month": prev_m + 1, "exists": (prev_y, prev_m + 1) in exists},
            "next": {"year": next_y, "month": next_m + 1, "exists": (next_y, next_m + 1) in exists},
            "copy_source": dict(latest_before) if latest_before else None,
            "kinds": calc.KIND_LABEL, "methods": calc.METHODS}


@route("GET", r"/api/month/(\d{4})/(\d{1,2})")
def get_month(req, y, m):
    y, m = v_ym(y, m)
    return month_payload(req.conn, y, m)


@route("POST", r"/api/month/(\d{4})/(\d{1,2})/undo-change")
def undo_change(req, y, m):
    period = v_ym(y, m)
    data = req.json()
    with request_tx(req):
        try:
            entries = history.checked(req.conn, period, data.get("token"))
            if entries[-1]["action"] in history.CLEAR:
                require_password(req, data.get("password"))
            history.undo(req.conn, period, entries)
        except (ValueError, sqlite3.IntegrityError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "En koppling har ändrats. Inget har ångrats."
            raise ApiError(409, message) from exc
        return month_payload(req.conn, *period)


@route("POST", r"/api/month/(\d{4})/(\d{1,2})/status")
def set_month_status(req, y, m):
    y, m = v_ym(y, m)
    data = req.json()
    status = data.get("status")
    if status not in ("new", "started", "done"):
        raise ApiError(400, "Välj en giltig månadsstatus.")
    with request_tx(req):
        mo, items = calc.load_month(req.conn, y, m)
        if not mo:
            raise ApiError(404, "Skapa månaden först.")
        _, revision = planning.month_progress(req.conn, y, m, mo, items)
        if data.get("revision") != revision:
            raise ApiError(409, "Månaden har ändrats. Granska den på nytt.")
        before = history.snapshot(req.conn, (y, m))
        req.conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
                         (f"month-status-{mo['id']}", status))
        history.record(req.conn, [before], "status")
    return month_payload(req.conn, y, m)


@route("POST", r"/api/month/(\d{4})/(\d{1,2})/copy-year/(preview|apply|undo-preview|undo)")
def copy_year(req, y, m, action):
    period = v_ym(y, m)
    data = req.json()
    try:
        with request_tx(req):
            if action.startswith("undo"):
                proposal = planning.year_undo_preview(req.conn, period)
            else:
                proposal, plans = planning.preview_year(req.conn, period, data.get("excluded", []),
                                                        data.get("excluded_months"))
            if action.endswith("preview"):
                return proposal
            if data.get("revision") != proposal["revision"]:
                raise ApiError(409, "Underlaget har ändrats. Granska förslaget igen.")
            year = proposal["year"]
            if action == "undo":
                months = proposal["months"]
                for month in months:
                    planning.undo(req.conn, (year, month))
            else:
                batch = db.new_series()
                months = [plan["dst"][1] for plan in plans]
                for plan in plans:
                    planning.apply(req.conn, plan, batch=batch)
            if months:
                db.audit(req.conn, "year_copy_" + action, (period, year, months))
            return dict(year=year, months=months)
    except ValueError as exc:
        raise ApiError(400, str(exc))


@route("POST", r"/api/month/(\d{4})/(\d{1,2})/(preview|apply|undo)")
def plan_month(req, y, m, action):
    dst = v_ym(y, m)
    d = req.json()
    try:
        with request_tx(req):
            if action == "undo":
                plan = planning.undo_preview(req.conn, dst)
                if not plan or d.get("revision") != plan["revision"]:
                    raise ApiError(409, "Kopieringen eller månaden har ändrats. Ladda om och granska igen.")
                planning.undo(req.conn, dst, plan)
            else:
                src = None if d.get("mode") == "empty" else v_ym(d.get("year"), d.get("month"))
                plan = planning.preview(req.conn, src, dst, d.get("mode"), d.get("selected"), d.get("once"),
                                        fill_empty=d.get("fill_empty") is True)
                if action == "preview":
                    return plan
                if d.get("revision") != plan["revision"]:
                    raise ApiError(409, "Underlaget ändrades. Granska igen.")
                planning.apply(req.conn, plan)
            db.audit(req.conn, "month_" + action, dst)
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return month_payload(req.conn, *dst)


@route("POST", r"/api/month/(\d{4})/(\d{1,2})")
def create_month(req, y, m):
    y, m = v_ym(y, m)
    d = req.json()
    with request_tx(req):
        if d.get("copy_from"):
            sy, sm = v_ym(d["copy_from"].get("year"), d["copy_from"].get("month"))
            try:
                res = calc.copy_month(req.conn, (sy, sm), (y, m))
            except ValueError as exc:
                raise ApiError(400, str(exc)) from exc
        else:
            mid, created = db.get_or_create_month(req.conn, y, m)
            warnings = []
            added = calc.sync_subscriptions(req.conn, y, m, warnings=warnings)
            res = {"month_id": mid, "created": created, "added": added, "warnings": warnings}
        db.audit(req.conn, "month_create", f"{y}-{m} {res}")
    out = month_payload(req.conn, y, m)
    out["result"] = res
    return out


@route("PATCH", r"/api/month/(\d{4})/(\d{1,2})")
def patch_month(req, y, m):
    y, m = v_ym(y, m)
    d = req.json()
    f = {}
    if "gross" in d:
        f["gross"] = v_int(d["gross"], "Bruttolön", 0)
    if "living_budget" in d:
        f["living_budget"] = v_int(d["living_budget"], "Levnadsbudget", 0)
    if "note" in d:
        f["note"] = v_str(d["note"], "Anteckning", 2000)
    if not f:
        raise ApiError(400, "Inget att uppdatera")
    with request_tx(req):
        before = history.snapshot(req.conn, (y, m))
        mid, _ = db.get_or_create_month(req.conn, y, m)
        if "before" in d:
            old = req.conn.execute("SELECT * FROM months WHERE id=?", (mid,)).fetchone()
            if d["before"] != {key: old[key] for key in f}:
                raise ApiError(409, "Uppgiften har ändrats. Ladda om månaden.")
        req.conn.execute(f"UPDATE months SET {', '.join(k + '=?' for k in f)} WHERE id=?", [*f.values(), mid])
        history.record(req.conn, [before], "month", label=", ".join(
            {"gross": "Bruttolön", "living_budget": "Levnadsbudget", "note": "Anteckning"}[k] for k in f))
    return month_payload(req.conn, y, m)


@route("POST", r"/api/month/(\d{4})/(\d{1,2})/sync-subs")
def sync_subs(req, y, m):
    req.json()
    y, m = v_ym(y, m)
    with request_tx(req):
        warnings = []
        n = calc.sync_subscriptions(req.conn, y, m, warnings=warnings)
    out = month_payload(req.conn, y, m)
    out["result"] = {"added": n, "warnings": warnings}
    return out


def clear_state(conn, period, status_revision):
    checks = db.rows(conn.execute(
        "SELECT * FROM reserve_checks WHERE year=? AND month=? ORDER BY account_id", period))
    moves = db.rows(conn.execute("SELECT * FROM account_transfers WHERE year=? AND month=? ORDER BY id", period))
    return dict(revision=planning.digest([period, status_revision, checks, moves]), checks=len(checks), transfers=len(moves))


@route("DELETE", r"/api/month/(\d{4})/(\d{1,2})")
def delete_month(req, y, m):
    return clear_month(req, y, m, remove=True)


@route("POST", r"/api/month/(\d{4})/(\d{1,2})/reset")
def reset_month(req, y, m):
    return clear_month(req, y, m, remove=False)


def checked_backup(tag):
    """Anropas under skrivlåset före första ändringen."""
    try:
        name = backup.create_backup(tag)
        if backup.validate_file(backup.backup_path(name)):
            raise ValueError("Ogiltig kopia")
        return name
    except (OSError, sqlite3.Error, ValueError) as exc:
        raise ApiError(500, "Kunde inte säkra en kopia. Inga uppgifter har ändrats.") from exc


def clear_month(req, y, m, *, remove):
    period = v_ym(y, m)
    data = req.json()
    with request_tx(req):
        require_password(req, data.get("password"))
        mo, rows = calc.load_month(req.conn, *period)
        if not mo:
            raise ApiError(404, "Månaden finns inte längre.")
        _, revision = planning.month_progress(req.conn, *period, mo, rows)
        if data.get("revision") != clear_state(req.conn, period, revision)["revision"]:
            raise ApiError(409, "Månaden har ändrats. Ladda om och granska den igen.")
        # Separat läsanslutning ser exakt läget före rensning under samma skrivlås.
        name = checked_backup("foremanadsrensning")
        before = history.snapshot(req.conn, period)
        if remove:
            req.conn.execute("DELETE FROM account_transfers WHERE year=? AND month=?", period)
            req.conn.execute("DELETE FROM reserve_checks WHERE year=? AND month=?", period)
            req.conn.execute("DELETE FROM months WHERE id=?", (mo["id"],))
        else:
            req.conn.execute("UPDATE items SET actual=NULL, actual_fx=NULL, paid=0, ack=0 WHERE month_id=?",
                             (mo["id"],))
            req.conn.execute("DELETE FROM meta WHERE key=?", (f"month-status-{mo['id']}",))
        planning.forget_copy(req.conn, period, keep_rows=not remove)
        history.record(req.conn, [before], "remove" if remove else "reset")
        db.audit(req.conn, "month_delete" if remove else "month_reset", period)
    return {"ok": True, "backup": name}


def _fix_debt_budget(f, current=None):
    cur = dict(current or {})
    cur.update(f)
    if cur.get("kind") == "debt_payment" and (cur.get("amort") is not None or cur.get("interest") is not None):
        amount = calc.debt_payment_amount(cur.get("amort"), cur.get("interest"))
        if "amort" in f or "interest" in f:
            f["budget"] = amount
        elif "budget" in f and f["budget"] != amount:
            raise ApiError(400, "Ändra amortering och ränta för att ändra betalningen.")
    return f


def create_savings_for_item(req, fields, year, month, old=None):
    """Spara nytt konto och dess första rad i samma transaktion."""
    data = req.json().get("new_savings")
    if data is None:
        return
    if (not isinstance(data, dict) or fields.get("kind", (old or {}).get("kind")) != "savings_transfer"
            or fields.get("account_id") is not None):
        raise ApiError(400, "Välj antingen ett befintligt eller ett nytt sparkonto.")
    name = ACCOUNT_FIELDS["name"](data.get("name"))
    opening = ACCOUNT_FIELDS["opening"](data.get("opening"))
    owner = ACCOUNT_FIELDS["owner"](data.get("owner", ""))
    kind = data.get("kind", "savings")
    if kind not in ("savings", "child_savings", "isk"):
        raise ApiError(400, "Välj sparkonto, barnsparande eller ISK.")
    purpose = ""
    if kind == "isk":
        if opening is not None:
            raise ApiError(400, "Registrera marknadsvärde med datum för ISK.")
        kind, purpose = "savings", "isk"
    for row in req.conn.execute("SELECT name,owner FROM accounts WHERE kind IN ('savings','child_savings') AND archived=0"):
        if (row["name"].casefold(), (row["owner"] or "").casefold()) == (name.casefold(), owner.casefold()):
            raise ApiError(409, "Sparkontot finns redan. Välj kontot i listan eller ange en annan ägare.")
    fields["account_id"] = req.conn.execute(
        "INSERT INTO accounts(name,kind,owner,opening,opening_year,opening_month,purpose) VALUES(?,?,?,?,?,?,?)",
        (name, kind, owner, opening, year, month, purpose)).lastrowid
    db.forget_account(req.conn, fields["account_id"])


def require_active(conn, table, key, year):
    """En ny koppling kräver ett konto eller lån som inte är arkiverat det året."""
    row = conn.execute(f"SELECT * FROM {table} WHERE id=?", (key,)).fetchone()
    if row and calc.archived_in_year(conn, row, int(year), debt=table == "debts"):
        what = ("Lånet {} är arkiverat" if table == "debts" else
                "Reserven {} är arkiverad" if row["kind"] == "reserve" else "Kontot {} är arkiverat")
        raise ApiError(400, what.format(row["name"]) + f" {year}. Välj ett annat eller återaktivera det först.")


def check_new_links(req, row, old):
    """En befintlig rad får behålla sitt arkiverade underlag så länge kopplingen och typen är desamma."""
    for field, table, kinds in (("account_id", "accounts", ("reserve_alloc", "reserve_payment", "savings_transfer")),
                                ("debt_id", "debts", ("debt_payment",))):
        same = row.get(field) == old.get(field) and (row["kind"] == old.get("kind") or row["kind"] not in kinds)
        if row.get(field) and not same:
            require_active(req.conn, table, row[field], old.get("year") or req.json().get("year"))


def item_details(req, fields, old=None):
    old = old or {}
    merged = {**old, **fields}
    if old.get("kind") == "debt_payment" and merged["kind"] != "debt_payment":
        fields.update(debt_id=None, amort=None, interest=None)
    if merged.get("kind")=="reserve_payment" and any(
            k in fields and fields[k]!=old.get(k) for k in ("account_id","budget","actual")):
        fields["ack"]=0
    if merged.get("kind") in ("reserve_alloc","reserve_payment"):
        acc = req.conn.execute("SELECT kind FROM accounts WHERE id=?", (merged.get("account_id"),)).fetchone()
        if not acc or acc[0]!="reserve":
            raise ApiError(400, "Välj en reserv som konto.")
    if merged.get("kind") == "savings_transfer" and merged.get("account_id") and (
            old.get("kind") != "savings_transfer" or merged["account_id"] != old.get("account_id")):
        account = req.conn.execute("SELECT * FROM accounts WHERE id=?", (merged["account_id"],)).fetchone()
        year = old.get("year", req.json().get("year"))
        if account and year and (calc.archived_in_year(req.conn, account, int(year)) or
                                 not calc.visible_in_year(req.conn, account, int(year))):
            raise ApiError(400, "Välj ett konto som är aktivt det här året.")
        if account and account["kind"] == "bank" and account["id"] == calc.payroll_id(
                req.conn, int(year), calc.accounts_by_id(req.conn)):
            raise ApiError(400, "Välj ett annat konto än lönekontot för sparandet.")
        if not account or account["kind"] == "reserve":
            raise ApiError(400, "Välj ett sparkonto, barnsparande eller bankkonto för sparöverföringen.")
    if fields.get("account_id") and not req.conn.execute(
            "SELECT 1 FROM accounts WHERE id=?", (fields["account_id"],)).fetchone():
        raise ApiError(404, "Kontot finns inte.")
    if fields.get("debt_id") and not req.conn.execute(
            "SELECT 1 FROM debts WHERE id=?", (fields["debt_id"],)).fetchone():
        raise ApiError(404, "Skulden finns inte.")
    check_new_links(req, {**old, **fields}, old)
    for key in ("budget","actual"):
        name = key+"_fx"
        data = req.json().get(name)
        if data is None:
            if key in fields and fields[key] != old.get(key):
                fields[name] = None
            continue
        if not isinstance(data,dict) or data.get("currency") not in fx_quote.CURRENCIES:
            raise ApiError(400,"Felaktig valuta.")
        amount = v_int(data.get("amount"),"Belopp",1,10**12)
        rate = v_int(data.get("rate_micro"),"Kurs",1,10**10)
        if key not in fields or subs.convert(amount,rate)!=fields[key]:
            raise ApiError(400,"Beloppet stämmer inte med valutakursen.")
        fields[name] = json.dumps(dict(amount=amount, currency=data["currency"], rate_micro=rate,
                date=v_date(data.get("date"),"Kursdatum"), source=v_str(data.get("source"),"Källa",32)))


@route("POST", "/api/fx/quote")
def quote_amount(req):
    d=req.json()
    try:
        return fx_quote.quote(req.conn,d.get("currency"),d.get("amount"),AUTO_FX_FETCHER or _fetch_json)
    except ValueError as exc:
        raise ApiError(400,str(exc))


@route("POST", r"/api/accounts/(\d+)/check")
def check_balance(req,aid):
    d=req.json()
    y,m=v_ym(d.get("year"),d.get("month"))
    if "balance" not in d:
        raise ApiError(400, "Ange ett saldo eller ångra avstämningen.")
    balance=v_int(d.get("balance"),"Avstämt saldo",null=True)
    with request_tx(req):
        account = req.conn.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
        if not account or account["purpose"] == "isk" or not calc.visible_in_year(req.conn, account, y):
            raise ApiError(400, "Välj ett konto för året. Använd Marknadsvärde för ISK.")
        regular = account["kind"] != "reserve"
        start = calc.opening_period(req.conn, "accounts", account)
        if balance is not None and (calc.archived_in_year(req.conn, account, y) or
                                    (regular and start and start > (y, m))):
            raise ApiError(400, "Välj ett aktivt konto för månaden.")
        if regular or "expected" in d:
            row = calc.account_ledger(req.conn, int(aid), calendar_year=y)["rows"][m-1]
            if ("before" not in d or "expected" not in d or d["expected"] != row["before_check"]
                    or d.get("revision") != planning.digest(dict(account))):
                raise ApiError(409, "Underlaget har ändrats. Ladda om och kontrollera saldot på nytt.")
        if not calc.load_month(req.conn,y,m)[0]:
            raise ApiError(400,"Skapa månaden först.")
        if "before" in d:
            old = req.conn.execute("SELECT balance FROM reserve_checks WHERE account_id=? AND year=? AND month=?",
                                   (aid, y, m)).fetchone()
            if d["before"] != (old[0] if old else None):
                raise ApiError(409, "Avstämningen har ändrats. Ladda om månaden innan du fortsätter.")
        if balance is None:
            req.conn.execute("DELETE FROM reserve_checks WHERE account_id=? AND year=? AND month=?",(aid,y,m))
        else:
            if not regular:
                req.conn.execute("UPDATE accounts SET budget_only=0 WHERE id=?", (aid,))
            req.conn.execute("INSERT OR REPLACE INTO reserve_checks VALUES(?,?,?,?)",(aid,y,m,balance))
    return month_payload(req.conn,y,m)


@route("POST", r"/api/month/(\d{4})/(\d{1,2})/salary")
def set_salary(req, y, m):
    """Snabbfältet får bara ändra den enda lönerad användaren såg."""
    y, m = v_ym(y, m)
    data = req.json()
    value = v_int(data.get("amount"), "Lön")
    with request_tx(req):
        mo, items = calc.load_month(req.conn, y, m)
        rows = [i for i in items if i["kind"] == "net_salary"]
        row = rows[0] if rows else {}
        if row and "revision" in data and data["revision"] != planning.digest(dict(row, year=y, month=m)):
            raise ApiError(409, "Lönen har ändrats. Ladda om månaden.")
        if not mo or len(rows) > 1 or any(row.get(k) != data.get(k) for k in ("id", "budget", "actual")):
            raise ApiError(409, "Löneunderlaget har ändrats. Kontrollera fliken Inkomster.")
        before = history.snapshot(req.conn, (y, m))
        if not row:
            req.conn.execute("INSERT INTO items(month_id,kind,label,budget,recurring,series_key) "
                             "VALUES(?,'net_salary','Lön',?,1,?)", (mo["id"], value, db.new_series()))
        elif row["actual"] is not None:
            req.conn.execute("UPDATE items SET actual=?,actual_fx=NULL WHERE id=?", (value, row["id"]))
        else:
            req.conn.execute("UPDATE items SET budget=?,budget_fx=NULL WHERE id=?", (value, row["id"]))
        history.record(req.conn, [before], "edit" if row else "add", label=row["label"] if row else "Lön")
    return month_payload(req.conn, y, m)


@route("POST", r"/api/month/(\d{4})/(\d{1,2})/allocation")
def set_allocation(req,y,m):
    y,m=v_ym(y,m)
    d=req.json()
    aid=v_int(d.get("account_id"),"Konto",1,10**9)
    value=v_int(d.get("amount"),"Avsättning",0)
    with request_tx(req):
        acc=req.conn.execute("SELECT * FROM accounts WHERE id=? AND kind='reserve'",(aid,)).fetchone()
        mo,items=calc.load_month(req.conn,y,m)
        if not acc or not mo or not calc.visible_in_year(req.conn, acc, y):
            raise ApiError(400,"Konto eller månad saknas.")
        rows=[i for i in items if i["kind"]=="reserve_alloc" and i["account_id"]==aid]
        if len(rows)>1:
            raise ApiError(409,"Det finns flera avsättningar. Ändra respektive rad.")
        row=rows[0] if rows else {}
        if row and "revision" in d and d["revision"] != planning.digest(dict(row, year=y, month=m)):
            raise ApiError(409, "Avsättningen har ändrats. Ladda om månaden.")
        if row.get("id")!=d.get("item_id") or row.get("budget")!=d.get("before") or row.get("actual")!=d.get("actual"):
            raise ApiError(409,"Raden har ändrats. Ladda om månaden.")
        before = history.snapshot(req.conn, (y, m))
        if row:
            req.conn.execute("UPDATE items SET budget=?,budget_fx=NULL WHERE id=?",(value,row["id"]))
        else:
            require_active(req.conn, "accounts", aid, y)
            req.conn.execute("INSERT INTO items(month_id,kind,label,budget,account_id,series_key) "
                             "VALUES(?,'reserve_alloc',?,?,?,?)",(mo["id"],acc["name"],value,aid,db.new_series()))
        history.record(req.conn, [before], "edit" if row else "add", label=row["label"] if row else acc["name"])
    return month_payload(req.conn,y,m)


def item_schedules(conn, year, month):
    """Visa även när ett äldre Excel-blad har en egen rad för samma tjänst."""
    first, last = subs.month_bounds(year, month)
    result = {}
    prices = {}
    for price in conn.execute("SELECT * FROM sub_prices ORDER BY id"):
        prices.setdefault(price["sub_id"], []).append(dict(price))
    for row in conn.execute("SELECT * FROM subscriptions WHERE start_date<=? "
                            "AND (end_date IS NULL OR end_date>=?) "
                            "AND (cycle NOT IN ('once','lifetime') OR start_date>=?) ORDER BY id",
                            (last.isoformat(), first.isoformat(), first.isoformat())):
        schedule = dict(row, prices=prices.get(row["id"], []))
        planned = subs.add_months(first, 0, subs.anchor_day(schedule))
        schedule["price"] = subs.price_at(schedule["prices"], planned)
        schedule["changes"] = sorted((p for p in schedule["prices"] if p["valid_from"] > planned.isoformat()),
                                     key=lambda p: p["valid_from"])
        result.setdefault(planning.contract_name(row["name"]), []).append(schedule)
    return result


def item_period(conn, item, schedules):
    matches = schedules.get(planning.contract_name(item["label"]), [])
    schedule = next((s for s in matches if s["id"] == item.get("subscription_id")), None)
    if not schedule and len(matches) == 1:
        schedule = matches[0]
    cycle = "month" if item.get("recurring", 1) else "once"
    price, confirm_sek = period_price(conn, schedule, item)
    return dict(cycle=schedule["cycle"] if schedule else cycle, scheduled=bool(schedule),
                end_date=schedule["end_date"] if schedule else None, revision=planning.digest(matches),
                price=confirm_sek or price, confirm_sek=bool(confirm_sek),
                changes=schedule["changes"] if schedule else [])


def period_price(conn, schedule, row):
    """Utgå från månadens sparade belopp även när det ändrades före periodbytet."""
    quote = planning.copied_fx(row) if row.get("budget_fx") else None
    if quote:
        return dict(amount=quote["amount"], currency=quote["currency"]), None
    current = schedule and schedule["price"]
    sek = dict(amount=row.get("budget", 0), currency="SEK")
    if not current or current["currency"] == "SEK":
        return sek, None
    # Radens låsta kurs avgör om beloppet fortfarande är det utländska priset.
    rate = conn.execute("SELECT rate_micro FROM fx_rates WHERE id=? AND currency=?",
                        (row.get("fx_rate_id"), current["currency"])).fetchone()
    if rate and subs.convert(current["amount"], rate[0]) == sek["amount"]:
        return current, None
    return sek, current


def selected_prices(data, schedule, date):
    """Priser som hör till det förra intervallet måste väljas aktivt."""
    if not schedule:
        return []
    choices = data.get("keep_prices", [])
    upcoming = {p["id"]: p for p in schedule["changes"] if p["valid_from"] > date}
    if not isinstance(choices, list) or any(type(i) is not int or i not in upcoming for i in choices):
        raise ApiError(400, "Kontrollera valda prisändringar och första betalningsdatum.")
    if schedule["changes"] and "keep_prices" not in data and schedule["start_date"][:7] == date[:7]:
        raise ApiError(409, "Kontrollera vilka prisändringar som ska behållas före periodbytet.")
    return [p for i, p in upcoming.items() if i in choices]



def period_start(schedule, old, fields, first):
    """(startdatum, ursprunglig dag) när perioden ändras. Bara ett nytt valt datum flyttar debiteringsdagen."""
    due = {**old, **fields}.get("due_date")
    if not old or fields.get("due_date", old.get("due_date")) != old.get("due_date"):
        return due or first.isoformat(), None
    anchor = old.get("anchor_day")
    if schedule:
        planned = subs.add_months(first, 0, subs.anchor_day(schedule)).isoformat()
        if old.get("subscription_id") or not due or due == planned:
            due, anchor = planned, subs.anchor_day(schedule)
    due = due or first.isoformat()
    # Spara dagen bara när en kort månad har dragit in datumet.
    keep = anchor and subs.anchor_day(dict(start_date=due, anchor_day=anchor)) != subs.parse_date(due).day
    return due, anchor if keep else None


def set_item_period(req, fields, year, month, old=None):
    """Period och månadspost sparas i samma transaktion, även för en importerad rad."""
    data = req.json()
    if "cycle" not in data:
        return
    old = old or {}
    row = {**old, **fields}
    cycle = data["cycle"]
    if (row["kind"] not in ("card_sub", "autogiro", "bill")
            or (row["kind"] != "card_sub" and not old.get("subscription_id"))
            or cycle not in (*subs.CYCLE_MONTHS, "once")):
        raise ApiError(400, "Välj en giltig period för abonnemanget.")
    conn = req.conn
    schedules = item_schedules(conn, year, month)
    name = planning.contract_name(row["label"])
    matches = schedules.get(name, [])
    linked_id = old.get("subscription_id")
    had_period = old.get("kind") == "card_sub" or linked_id
    if had_period and data.get("period_revision") != item_period(conn, old, schedules)["revision"]:
        raise ApiError(409, "Betalningsschemat har ändrats. Ladda om månaden.")
    same_name = had_period and name == planning.contract_name(old["label"])
    if len(matches) > 1 or (matches and not same_name):
        raise ApiError(409, "Kontrollera betalningsscheman med samma namn under Abonnemang.")
    schedule = matches[0] if matches else None
    if linked_id:
        # En redan sparad framtida rad kan tillhöra en tidigare avslutad period.
        active_ids = {s["id"] for group in schedules.values() for s in group}
        other = linked_id in active_ids and schedule and schedule["id"] != linked_id
        if not schedule or other or row["kind"] != old["kind"]:
            raise ApiError(409, "Kontrollera namn och giltighetstid i abonnemangets betalningsschema.")
    if not schedule and cycle in ("month", "once"):
        fields["recurring"] = int(cycle == "month")
        return

    first, last = subs.month_bounds(year, month)
    date, anchor = period_start(schedule, old, fields, first)
    if not first.isoformat() <= date <= last.isoformat():
        raise ApiError(400, "Välj ett datum i den månad då abonnemanget betalas.")
    if not name or row.get("budget", 0) <= 0:
        raise ApiError(400, "Ange namn och hela avgiften i Budget för betalningsmånaden.")
    if any(planning.contract_name(i["label"]) == name and i["id"] != old.get("id")
           and i["kind"] in ("card_sub", "autogiro", "bill")
           for i in calc.load_month(conn, year, month)[1]):
        raise ApiError(409, "Det finns flera poster med samma namn. Ge abonnemanget ett eget namn.")
    if not schedule and any(planning.contract_name(s["name"]) == name for s in conn.execute(
            "SELECT name FROM subscriptions WHERE start_date>?", (last.isoformat(),))):
        raise ApiError(409, "Det finns redan ett kommande betalningsschema med det namnet.")

    selected, confirm_sek = period_price(conn, schedule, row)
    price, currency = selected["amount"], selected["currency"]
    if confirm_sek and data.get("confirm_sek") is not True:
        raise ApiError(400, "Ange pris med valuta eller bekräfta ett fast pris i kronor.")
    keep = selected_prices(data, schedule, date)
    if schedule and (price, currency) != (old.get("orig_amount"), old.get("orig_currency")):
        fields.update(orig_amount=price, orig_currency=currency, fx_rate_id=None)
    method = row.get("method", "")
    values = dict(name=row["label"], category=row.get("category", ""), kind=row["kind"],
                  cycle=cycle, start_date=date, method=method, anchor_day=anchor, payment_group=row.get("payment_group"))
    if schedule:
        guard_schedule(conn, {**schedule, **values}, schedule)
        if schedule["kind"] != row["kind"]:
            raise ApiError(409, "Samma namn finns i en annan grupp. Kontrollera betalningsschemat.")
        sid = schedule["id"]
        validate_contract_period({**schedule, **values})
        if schedule["start_date"] >= first.isoformat():
            move_start_price(conn, sid, schedule["start_date"], date)
            # Schemat börjar i vald månad. Behåll tidigare prisrader och valda ändringar.
            for change in schedule["changes"]:
                if change not in keep:
                    conn.execute("DELETE FROM sub_prices WHERE id=? AND sub_id=?", (change["id"], sid))
            conn.execute("UPDATE subscriptions SET cycle=?,start_date=?,anchor_day=?,method=?,payment_group=? WHERE id=?",
                         (cycle, date, anchor, method, values["payment_group"], sid))
        else:
            # Behåll tidigare kalender, priser och länkar. Ändra bara från vald månad.
            conn.execute("UPDATE subscriptions SET end_date=? WHERE id=?",
                         ((first - dt.timedelta(days=1)).isoformat(), sid))
            for key in ("end_date", "cancelled_on", "notice_days", "note"):
                values[key] = schedule[key]
    if not schedule or schedule["start_date"] < first.isoformat():
        values["id"] = db.new_subscription_id(conn)
        sid = conn.execute(f"INSERT INTO subscriptions({','.join(values)}) "
                           f"VALUES({','.join('?' for _ in values)})", list(values.values())).lastrowid
        # När perioden delas finns hela den tidigare prislistan kvar på det avslutade schemat.
        conn.executemany("INSERT INTO sub_prices(sub_id,valid_from,amount,currency) VALUES(?,?,?,?)",
                         [(sid, p["valid_from"], p["amount"], p["currency"]) for p in keep])
    conn.execute("INSERT INTO sub_prices(sub_id,valid_from,amount,currency) VALUES(?,?,?,?) "
                 "ON CONFLICT(sub_id,valid_from) DO UPDATE SET amount=excluded.amount,currency=excluded.currency",
                 (sid, date, price, currency))
    fields.update(subscription_id=sid, recurring=0)


@route("POST", "/api/items")
def add_item(req):
    d = req.json()
    y, m = v_ym(d.get("year"), d.get("month"))
    f = clean(ITEM_FIELDS, d)
    f.setdefault("kind", "bill")
    f.setdefault("label", "")
    if not f["label"]:
        f["label"] = calc.KIND_LABEL[f["kind"]]
    if f["kind"] in ("reserve_payment", "card_invoice"):
        f.setdefault("recurring", 0)
    _fix_debt_budget(f)
    with request_tx(req):
        before = history.snapshot(req.conn, (y, m))
        create_savings_for_item(req, f, y, m)
        item_details(req, f)
        set_item_period(req, f, y, m)
        mid, _ = db.get_or_create_month(req.conn, y, m)
        f["month_id"] = mid
        f["series_key"] = db.new_series()
        f.setdefault("sort", (req.conn.execute("SELECT COALESCE(MAX(sort),0)+1 FROM items WHERE month_id=?",
                                               (mid,)).fetchone()[0]))
        cur = req.conn.execute(f"INSERT INTO items({', '.join(f)}) VALUES({', '.join('?' for _ in f)})",
                               list(f.values()))
        iid = cur.lastrowid
        if not f.get("subscription_id") and "new_savings" not in d:
            history.record(req.conn, [before], "add", label=f["label"])
    out = month_payload(req.conn, y, m)
    out["item_id"] = iid
    return out


def _item_month(conn, iid):
    r = conn.execute("SELECT i.*, mo.year, mo.month FROM items i JOIN months mo ON mo.id=i.month_id WHERE i.id=?",
                     (iid,)).fetchone()
    if not r:
        raise ApiError(404, "Posten finns inte")
    return dict(r)


def _checked_item(req, iid):
    """Kontrollera hela ursprungsraden, inklusive period och serie, under skrivlåset."""
    item = _item_month(req.conn, int(iid))
    if req.headers.get("If-Match") != '"' + planning.digest(item) + '"':
        raise ApiError(409, "Posten har ändrats. Ladda om månaden och kontrollera uppgifterna.")
    return item


def forward_plan(req, source, fields):
    data = req.json()
    if ("budget" not in fields or "cycle" in data or "new_savings" in data
            or any(k in fields and fields[k] != source[k] for k in
                   ("kind", "label", "account_id", "debt_id", "recurring", "amort", "interest"))):
        raise ApiError(400, "Ändra budgetbeloppet separat från radens namn, konto eller period.")
    before = v_int(data.get("previous_budget", source["budget"]), "Tidigare belopp")
    fx = fields.get("budget_fx", source["budget_fx"])
    try:
        return forward.preview(req.conn, source, before, fields["budget"], fx)
    except ValueError as exc:
        raise ApiError(400, str(exc))


@route("POST", r"/api/items/(\d+)/forward-preview")
def preview_forward(req, iid):
    with request_tx(req):
        source = _checked_item(req, iid)
        fields = clean(ITEM_FIELDS, req.json())
        item_details(req, fields, source)
        return forward_plan(req, source, fields)[0]


@route("PATCH", r"/api/items/(\d+)")
def patch_item(req, iid):
    f = clean(ITEM_FIELDS, req.json())
    if not f and "new_savings" not in req.json() and "cycle" not in req.json():
        raise ApiError(400, "Inget att uppdatera")
    with request_tx(req):
        it = _checked_item(req, iid)
        before = [history.snapshot(req.conn, (it["year"], it["month"]))]
        options = {}
        create_savings_for_item(req, f, it["year"], it["month"], it)
        if "due_date" in f and f["due_date"] != it["due_date"]:
            f["anchor_day"] = None
        _fix_debt_budget(f, it)
        item_details(req, f, it)
        set_item_period(req, f, it["year"], it["month"], it)
        if "forward_revision" in req.json():
            plan, ids = forward_plan(req, it, f)
            if plan["revision"] != req.json()["forward_revision"]:
                raise ApiError(409, "Underlaget har ändrats. Granska månaderna igen.")
            before.extend(history.snapshot(req.conn, p["period"]) for p in plan["months"] if not p["reason"])
            sid = it["subscription_id"]
            options = dict(sid=sid, old_prices=history.prices(req.conn, sid),
                           start=plan["price_from"], stop=plan["price_until"])
            if "previous_budget" in req.json():
                options["inline"] = it["id"], req.json()["previous_budget"]
            forward.apply(req.conn, it, plan, ids, f["budget"], f.get("budget_fx", it["budget_fx"]))
            if it["orig_currency"] == "SEK":
                f["orig_amount"] = f["budget"]
        req.conn.execute(f"UPDATE items SET {', '.join(k + '=?' for k in f)} WHERE id=?", [*f.values(), it["id"]])
        if "cycle" not in req.json() and "new_savings" not in req.json():
            history.record(req.conn, before, "forward" if options else "edit", label=it["label"], **options)
        return month_payload(req.conn, it["year"], it["month"])


@route("DELETE", r"/api/items/(\d+)")
def delete_item(req, iid):
    with request_tx(req):
        it = _checked_item(req, iid)
        before = history.snapshot(req.conn, (it["year"], it["month"]))
        req.conn.execute("DELETE FROM items WHERE id=?", (it["id"],))
        history.record(req.conn, [before], "delete", label=it["label"])
    return month_payload(req.conn, it["year"], it["month"])


@route("POST", r"/api/items/(\d+)/cover-shortage")
def cover_shortage(req, iid):
    """Räkna om under skrivlåset så att ett nytt försök inte kan dubblera avsättningen."""
    expected = req.json().get("shortage")
    with request_tx(req):
        it = _checked_item(req, iid)
        if it["kind"] != "reserve_payment" or not it["account_id"]:
            raise ApiError(400, "Posten är ingen betalning ur reserv")
        require_active(req.conn, "accounts", it["account_id"], it["year"])
        led = calc.account_ledger(req.conn, it["account_id"], (it["year"], it["month"]))
        row = next((r for r in led["rows"] if (r["year"], r["month"]) == (it["year"], it["month"])), None)
        if not row or row["closing"] is None or row["closing"] >= 0:
            raise ApiError(400, "Det finns inget känt underskott att täcka")
        if row.get("check") is not None:
            raise ApiError(409, "Slutsaldot är avstämt. Kontrollera avstämningen innan du täcker underskottet.")
        if expected != -row["closing"]:
            raise ApiError(409, "Underskottet har ändrats. Ladda om månaden.")
        req.conn.execute("INSERT INTO items(month_id, kind, label, budget, account_id, recurring, series_key, note) "
                         "VALUES(?,?,?,?,?,0,?,?)", (it["month_id"], "reserve_alloc", "Täckning av underskott",
                                                     -row["closing"], it["account_id"], db.new_series(),
                                                     f"Underskott vid {it['label']}"))
        req.conn.execute("UPDATE items SET ack=1 WHERE id=?", (it["id"],))
    return month_payload(req.conn, it["year"], it["month"])


@route("POST", r"/api/month/(\d{4})/(\d{1,2})/forward/(preview|apply)")
def month_forward(req, y, m, action):
    period = v_ym(y, m)
    data = req.json()
    field = v_str(data.get("field"), "Månadsuppgift")
    before = v_int(data.get("before"), "Tidigare belopp", 0)
    amount = v_int(data.get("amount"), "Nytt belopp", 0)
    try:
        with request_tx(req):
            plan = forward.month_preview(req.conn, period, field, before, amount)
            if action == "preview":
                return plan
            if data.get("revision") != plan["revision"]:
                raise ApiError(409, "Underlaget har ändrats. Granska månaderna igen.")
            forward.apply_month(req.conn, plan, field, amount)
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return month_payload(req.conn, *period)


@route("GET", r"/api/compare/(\d{4})/(\d{1,2})/(\d{4})/(\d{1,2})")
def compare_months(req, y, m, other_y, other_m):
    return planning.compare_months(req.conn, v_ym(y, m), v_ym(other_y, other_m))


# ---------- år ----------

@route("GET", r"/api/year/(\d{4})")
def year_view(req, y):
    y, _ = v_ym(y, 1)
    out = calc.year_summary(req.conn, y)
    out["forecast"] = planning.forecast(req.conn, y)
    cmp_ = req.query.get("compare")
    if cmp_:
        comparison, _ = v_ym(cmp_, 1)
        out["compare"] = calc.year_summary(req.conn, comparison)
    return out


@route("GET", r"/api/year/(\d{4})/drill")
def year_drill(req, y):
    year, month = v_ym(y, req.query.get("month", 1))
    try:
        items = calc.drill(req.conn, year, req.query.get("metric", ""), month if "month" in req.query else None)
    except ValueError as e:
        raise ApiError(400, str(e))
    for i in items:
        i["eff"] = calc.eff(i)
    return {"items": items, "total": sum(i["eff"] for i in items)}


# ---------- konton, reserver, skulder ----------

def reserve_purpose(value):
    if value in ("", "transport", "tax", "other", "isk"):
        return value
    if isinstance(value, str) and value.startswith("other:"):
        label = v_str(value[6:], "Eget syfte", 60)
        if label:
            return "other:" + label
    raise ApiError(400, "Ange ett syfte för reserven.")


ACCOUNT_FIELDS = {
    "separate": lambda v: int(bool(v)),
    "budget_only": lambda v: int(bool(v)),
    "annual_cost": lambda v: v_int(v,"Årskostnad",0,null=True),
    "name": lambda v: v_str(v, "Namn", 80) or (_ for _ in ()).throw(ApiError(400, "Namn saknas")),
    "kind": lambda v: v if v in ("bank", "savings", "child_savings", "reserve") else (_ for _ in ()).throw(ApiError(400, "Ogiltig kontotyp")),
    "purpose": reserve_purpose,
    "owner": lambda v: v_str(v, "Ägare", 60),
    "opening": lambda v: v_int(v, "Ingångssaldo", null=True),
    "opening_year": lambda v: None if v in (None, "") else v_int(v, "År", 1900, 2200),
    "opening_month": lambda v: None if v in (None, "") else v_int(v, "Månad", 1, 12),
    "goal": lambda v: v_int(v, "Sparmål", 0, null=True),
    "goal_date": lambda v: v_date(v, "Måldatum"),
    "note": lambda v: v_str(v, "Anteckning", 500),
    "archived": lambda v: 1 if v else 0,
}


def payroll_years(conn, *years):
    """Lönekontot vid varje år då valet kan växla: {år: konto-id eller None}."""
    points = {1900, *years}
    for key, value in conn.execute("SELECT key,value FROM meta WHERE key LIKE 'archived-accounts-%' "
                                   "OR key LIKE 'secondary-bank-%' OR key LIKE 'payroll-from-%'"):
        if value != "extra":
            points.add(int(key[-4:] if key.startswith("payroll-from-") else value))
    accounts = calc.accounts_by_id(conn)
    return {y: calc.payroll_id(conn, y, accounts) for y in sorted(points)}


def check_payroll_target(conn, aid, start):
    accounts = calc.accounts_by_id(conn)
    for year, in conn.execute("SELECT DISTINCT year FROM months m JOIN items i ON i.month_id=m.id "
                              "WHERE i.kind='savings_transfer' AND i.account_id=? AND m.year>=?", (aid, start)):
        if calc.payroll_id(conn, year, accounts) == aid:
            raise ApiError(409, f"Kontot tar emot sparande under {year}. Kontrollera sparraderna innan du byter lönekonto.")


def preserve_payroll(req, aid):
    """Behåll lönekontots historik och skilj befintliga extrakonton från ett framtida lönekonto."""
    year, _ = v_ym(req.query.get("year", dt.date.today().year), 12)
    roles = payroll_years(req.conn, year)
    if int(aid) in [owner for y, owner in roles.items() if y >= year]:
        # Ett återaktiverat konto som var lönekonto tidigare år är inget extrakonto.
        req.conn.executemany("INSERT OR IGNORE INTO meta(key,value) VALUES(?, 'extra')",
                             [(f"secondary-bank-{a['id']}",) for a in calc.accounts_by_id(req.conn).values()
                              if a["kind"] == "bank" and a["id"] not in roles.values() and not a["archived"]])
    return int(aid) in roles.values()


def archive_period(req, table, old, archived):
    key = f"archived-{table}-{old['id']}"
    if not archived:
        req.conn.execute("DELETE FROM meta WHERE key=?", (key,))
        return
    year, _ = v_ym(req.query.get("year", dt.date.today().year), 12)
    if old["archived"] and calc.archived_in_year(req.conn, old, year, debt=table == "debts"):
        return  # Ett nytt försök får inte göra tidigare arkiverade år aktiva igen.
    req.conn.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, str(year)))


def validate_opening(fields, old=None, *, debt=False):
    old = dict(old or {})
    merged = {**old, **fields}
    names = ("opening", "opening_year", "opening_month")
    if all(merged.get(k) == old.get(k) for k in names):
        return
    amount, y, m = (merged.get(k) for k in names)
    if bool(y) != bool(m) or (amount is not None and not y):
        raise ApiError(400, "Ange både år och månad för ingångssaldot.")
    if old.get("opening") is not None and old.get("opening_year") and old.get("opening_month"):
        if (y, m) != (old["opening_year"], old["opening_month"]):
            hint = "Registrera avläst saldo i Historik." if debt else "Använd Stäm av saldo för en senare månad."
            raise ApiError(409, "Ingångssaldot har redan en startmånad. " + hint)


def has_transfers(conn, aid):
    return conn.execute("SELECT 1 FROM account_transfers WHERE source=? OR target=? LIMIT 1",
                        (aid, aid)).fetchone() is not None


def move_revision(account, row):
    return planning.digest([dict(account), row["year"], row["month"], row["check"],
                            row["before_check"], row["transfers"]])


@route("POST", "/api/transfers")
def move_money(req):
    data = req.json()
    y, m = v_ym(data.get("year"), data.get("month"))
    amount = v_int(data.get("amount"), "Belopp", 1)
    source = v_int(data.get("source"), "Från konto", 1)
    target = v_int(data.get("target"), "Till konto", 1)
    if source == target:
        raise ApiError(400, "Välj två olika konton.")
    with request_tx(req):
        revisions = []
        for aid in (source, target):
            a = req.conn.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
            if (not a or a["kind"] == "reserve" or a["purpose"] == "isk" or
                    calc.archived_in_year(req.conn, a, y) or
                    (calc.opening_period(req.conn, "accounts", a) or (0, 0)) > (y, m)):
                raise ApiError(400, "Välj aktiva bankkonton, sparkonton eller barnsparande.")
            row = calc.account_ledger(req.conn, aid, calendar_year=y)["rows"][m-1]
            if not row["exists"]:
                raise ApiError(400, "Skapa månaden först.")
            if row["check"] is not None:
                raise ApiError(409, "Ångra först avstämningen för månaden på de berörda kontona.")
            revisions.append(move_revision(a, row))
        if data.get("revisions") != revisions:
            raise ApiError(409, "Kontona har ändrats. Kontrollera överföringarna innan du fortsätter.")
        ident = secrets.token_hex(16)
        req.conn.execute("INSERT INTO account_transfers(id,year,month,source,target,amount) VALUES(?,?,?,?,?,?)",
                         (ident, y, m, source, target, amount))
    return {"id": ident}


@route("DELETE", r"/api/transfers/([a-f0-9]{32})")
def undo_transfer(req, ident):
    data = req.json()
    with request_tx(req):
        move = req.conn.execute("SELECT * FROM account_transfers WHERE id=?", (ident,)).fetchone()
        if not move or data.get("revision") != planning.digest(dict(move)):
            raise ApiError(409, "Överföringen har ändrats eller är redan borttagen.")
        if req.conn.execute("SELECT 1 FROM reserve_checks WHERE year=? AND month=? AND account_id IN (?,?)",
                            (move["year"], move["month"], move["source"], move["target"])).fetchone():
            raise ApiError(409, "Ångra först avstämningen för månaden på de berörda kontona.")
        req.conn.execute("DELETE FROM account_transfers WHERE id=?", (ident,))
    return {"ok": True}


def account_history(conn, account):
    if account["opening"] is not None:
        return "Kontot har ett ingångssaldo."
    aid = account["id"]
    if has_transfers(conn, aid):
        return "Kontot har överföringar."
    for table, reason in (("items", "Kontot har kopplade poster."),
                          ("reserve_checks", "Kontot har sparade avstämningar."),
                          ("investment_values", "Kontot har sparade marknadsvärden.")):
        if conn.execute(f"SELECT 1 FROM {table} WHERE account_id=? LIMIT 1", (aid,)).fetchone():
            return reason
    return ""


def account_locked(conn, account):
    # Även en tom extrabank ska behålla sin typ, men kan tas bort.
    return account["kind"] == "bank" or bool(account["archived"]) or bool(account_history(conn, account))


@route("GET", "/api/accounts")
def accounts(req):
    # Äldre klienter kan utelämna år. Gränssnittet skickar alltid valt kalenderår.
    year, _ = v_ym(req.query.get("year", dt.date.today().year), 12)
    until = (year, 12)
    archive = req.query.get("archive") == "1"
    payroll = calc.payroll_id(req.conn, year, calc.accounts_by_id(req.conn))
    payroll_accounts = set(payroll_years(req.conn, year).values())
    out = []
    for a in req.conn.execute("SELECT * FROM accounts ORDER BY archived, kind, id"):
        # Arkivet visar även konton utan poster under året. De ingår inte i årets saldon.
        archive_only = not calc.visible_in_year(req.conn, a, year)
        if archive_only and not (archive and a["archived"]):
            continue
        led = calc.account_ledger(req.conn, a["id"], calendar_year=year)
        rows = led["rows"]
        if a["kind"] != "reserve" and a["purpose"] != "isk":
            for row in rows:
                row["revision"] = move_revision(a, row)
        valuations = {date: amount for date, amount in req.conn.execute(
            "SELECT valued_on,amount FROM investment_values WHERE account_id=? AND valued_on BETWEEN ? AND ? ORDER BY valued_on",
            (a["id"], f"{year:04d}-01-01", f"{year:04d}-12-31"))} if a["purpose"] == "isk" else {}
        history = account_history(req.conn, a)
        out.append({**dict(a), "revision": planning.digest(dict(a)),
                    "payroll": a["id"] == payroll,
                    "archive_reason": "Kontot används eller har använts som lönekonto." if a["id"] in payroll_accounts else history,
                    "structure_locked": a["kind"] == "bank" or bool(a["archived"]) or bool(history),
                    "can_payroll": payroll is None and a["kind"] == "bank" and not a["archived"],
                    "goal_progress": calc.goal_progress(a, led), "valuations": valuations, "archive_only": archive_only,
                    "archived": archive_only or calc.archived_in_year(req.conn, a, year),
                    "simple_transport": calc.simple_transport(req.conn, a, until),
                    "balance": led["balance"], "actual_balance": led["actual_balance"],
                    "actual_as_of": led["actual_as_of"], "year_opening": rows[0]["actual_opening"],
                    "movement": sum(r["actual_net"] for r in rows), "ledger": rows})
    debts = []
    archived_debts = []
    for d in req.conn.execute("SELECT * FROM debts ORDER BY archived, id"):
        if not calc.visible_in_year(req.conn, d, year, debt=True):
            if calc.archived_in_year(req.conn, d, year, debt=True) and not calc.starts_after(d, year):
                archived_debts.append({"id": d["id"], "name": d["name"], "revision": planning.digest(dict(d))})
            continue
        led = calc.debt_ledger(req.conn, d["id"], until)
        previous = calc.debt_ledger(req.conn, d["id"], (year - 1, 12))
        first = calc.opening_period(req.conn, "debts", d)
        opening = d["opening"] if first == (year, 1) else previous["actual_balance"]
        debts.append({**dict(d), "revision": planning.digest(dict(d)),
                      "archived": calc.archived_in_year(req.conn, d, year, debt=True),
                      "year_opening": opening,
                      "balance": led["balance"], "actual_balance": led["actual_balance"],
                      "actual_as_of": led["actual_as_of"], "ledger": [r for r in led["rows"] if r["year"] == year]})
    # Sparflöden är egna månadsrader. Även sparande utan känt kontosaldo ska synas.
    savings = []
    labels = investment_labels()
    for row in calc.drill(req.conn, year, "savings_part"):
        savings.append(dict(id=row["id"], month=row["month"], label=row["label"], account_id=row["account_id"],
                            investment=is_investment(row, out, labels),
                            budget=row["budget"], actual=row["actual"], debit_status=calc.debit_status(row, row),
                            booked=calc.eff(row) if calc.booked(row, row) else None))
    transfers = [dict(t, revision=planning.digest(dict(t))) for t in req.conn.execute(
        "SELECT * FROM account_transfers WHERE year=? ORDER BY month,rowid", (year,))]
    return {"accounts": out, "transfers": transfers, "debts": debts, "archived_debts": archived_debts, "year": year, "savings": savings}


def validate_investment(fields, previous=None):
    account = {**dict(previous or {}), **fields}
    if previous and (previous["purpose"] == "isk") != (account["purpose"] == "isk"):
        raise ApiError(400, "Skapa ett separat ISK så att tidigare saldon bevaras.")
    if account.get("purpose") == "isk" and (account.get("kind") != "savings" or account.get("opening") is not None):
        raise ApiError(400, "ISK använder ett daterat marknadsvärde i stället för ingångssaldo.")


@route("POST", r"/api/accounts/(\d+)/valuation")
def save_valuation(req, aid):
    data = req.json()
    date = v_date(data.get("date"), "Värdedatum", null=False)
    remove = data.get("remove") is True
    amount = None if remove else v_int(data.get("amount"), "Marknadsvärde", 0)
    if date > calc.iso_today():
        raise ApiError(400, "Välj ett värdedatum som inte ligger i framtiden.")
    with request_tx(req):
        account = req.conn.execute("SELECT * FROM accounts WHERE id=? AND purpose='isk' AND kind='savings'", (aid,)).fetchone()
        if not account or account["archived"]:
            raise ApiError(400, "Välj ett aktivt ISK.")
        start = calc.opening_period(req.conn, "accounts", account)
        if start and tuple(map(int, date[:7].split("-"))) < start:
            raise ApiError(400, "Datumet ligger före kontots startmånad.")
        old = req.conn.execute("SELECT amount FROM investment_values WHERE account_id=? AND valued_on=?", (aid, date)).fetchone()
        if data.get("before") != (old[0] if old else None):
            raise ApiError(409, "Det finns redan ett annat värde för dagen. Ladda om och kontrollera beloppet.")
        if remove:
            if not old:
                raise ApiError(409, "Inget värde finns för det datumet.")
            req.conn.execute("DELETE FROM investment_values WHERE account_id=? AND valued_on=?", (aid, date))
        else:
            req.conn.execute("INSERT OR REPLACE INTO investment_values(account_id,valued_on,amount) VALUES(?,?,?)",
                             (aid, date, amount))
    return {"ok": True}


@route("POST", r"/api/accounts/(\d+)/payroll")
def select_payroll(req, aid):
    data = req.json()
    year, _ = v_ym(data.get("year"), 1)
    with request_tx(req):
        all_accounts = calc.accounts_by_id(req.conn)
        account = all_accounts.get(int(aid))
        if (not account or account["kind"] != "bank" or account["archived"]
                or not calc.visible_in_year(req.conn, account, year)):
            raise ApiError(400, "Välj ett aktivt bankkonto för året.")
        if data.get("name") != account["name"] or calc.payroll_id(req.conn, year, all_accounts) is not None:
            raise ApiError(409, "Kontona har ändrats. Ladda om och kontrollera lönekontot.")
        req.conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
                         (f"secondary-bank-{int(aid)}", str(year)))
        check_payroll_target(req.conn, int(aid), year)
    return {"ok": True}


@route("POST", "/api/accounts")
def add_account(req):
    f = clean(ACCOUNT_FIELDS, req.json())
    if not f.get("name") or not f.get("kind"):
        raise ApiError(400, "Namn och typ krävs")
    validate_investment(f)
    validate_opening(f)
    with request_tx(req):
        cur = req.conn.execute(f"INSERT INTO accounts({', '.join(f)}) VALUES({', '.join('?' for _ in f)})", list(f.values()))
        db.forget_account(req.conn, cur.lastrowid)
    return accounts(req)


@route("PATCH", r"/api/accounts/(\d+)")
def patch_account(req, aid):
    f = clean(ACCOUNT_FIELDS, req.json())
    if not f:
        raise ApiError(400, "Inget att uppdatera")
    with request_tx(req):
        old = checked_record(req, "accounts", aid)
        validate_investment(f, old)
        # En omklassning till bank kan även flytta äldre löner till ett lägre konto-id.
        if (any(k in f and f[k] != old[k] for k in ("kind", "purpose", "separate"))
                and (f.get("kind") == "bank" or account_locked(req.conn, old))):
            raise ApiError(409, "För att bevara historiken är kontotyp, syfte och separat konto låsta. "
                                "Skapa ett nytt konto för kommande månader.")
        validate_opening(f, old, debt=False)
        if f.get("archived") and not old["archived"]:
            preserve_payroll(req, aid)
        reactivate_bank = old["kind"] == "bank" and old["archived"] and f.get("archived") == 0
        payroll = payroll_years(req.conn) if reactivate_bank else {}
        # Ett tidigare arkiverat extrakonto kan ha missat markeringen när lönekontot arkiverades.
        # Äldre arkiv utan årtal kan sakna ett lönekonto för samtliga år.
        if any(payroll.values()) and int(aid) not in payroll.values():
            req.conn.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?, 'extra')",
                             (f"secondary-bank-{int(aid)}",))
        if "archived" in f:
            archive_period(req, "accounts", old, f["archived"])
        req.conn.execute(f"UPDATE accounts SET {', '.join(k + '=?' for k in f)} WHERE id=?", [*f.values(), int(aid)])
        # År där ett annat konto redan är lönekonto ska inte byta konto vid återaktivering.
        for year, owner in payroll.items():
            if owner and calc.payroll_id(req.conn, year, calc.accounts_by_id(req.conn)) != owner:
                req.conn.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (f"payroll-from-{year:04d}", str(owner)))
        if reactivate_bank:
            check_payroll_target(req.conn, int(aid), 1900)
    return accounts(req)


@route("DELETE", r"/api/accounts/(\d+)")
def delete_account(req, aid):
    with request_tx(req):
        old = checked_record(req, "accounts", aid)
        if preserve_payroll(req, aid) or account_history(req.conn, old):
            if req.query.get("empty_only") == "1":
                raise ApiError(409, "Kontot behöver bevaras. Ladda om sidan för att arkivera det.")
            archive_period(req, "accounts", old, True)
            req.conn.execute("UPDATE accounts SET archived=1 WHERE id=?", (int(aid),))
        else:
            req.conn.execute("DELETE FROM accounts WHERE id=?", (int(aid),))
            db.forget_account(req.conn, int(aid))
    return accounts(req)


DEBT_FIELDS = {
    "name": lambda v: v_str(v, "Namn", 80) or (_ for _ in ()).throw(ApiError(400, "Namn saknas")),
    "kind": lambda v: v if v in ("loan", "credit", "internal") else (_ for _ in ()).throw(ApiError(400, "Ogiltig skuldtyp")),
    "lender": lambda v: v_str(v, "Långivare", 80),
    "rate_bp": lambda v: v_int(v, "Ränta", 0, 100000),
    "opening": lambda v: v_int(v, "Ingående skuld", null=True),
    "opening_year": lambda v: None if v in (None, "") else v_int(v, "År", 1900, 2200),
    "opening_month": lambda v: None if v in (None, "") else v_int(v, "Månad", 1, 12),
    "note": lambda v: v_str(v, "Anteckning", 500),
    "archived": lambda v: 1 if v else 0,
}


@route("POST", "/api/debts")
def add_debt(req):
    f = clean(DEBT_FIELDS, req.json())
    if not f.get("name"):
        raise ApiError(400, "Namn krävs")
    validate_opening(f)
    with request_tx(req):
        req.conn.execute(f"INSERT INTO debts({', '.join(f)}) VALUES({', '.join('?' for _ in f)})", list(f.values()))
    return accounts(req)


@route("PATCH", r"/api/debts/(\d+)")
def patch_debt(req, did):
    f = clean(DEBT_FIELDS, req.json())
    if not f:
        raise ApiError(400, "Inget att uppdatera")
    with request_tx(req):
        old = checked_record(req, "debts", did)
        validate_opening(f, old, debt=True)
        if "archived" in f:
            archive_period(req, "debts", old, f["archived"])
        req.conn.execute(f"UPDATE debts SET {', '.join(k + '=?' for k in f)} WHERE id=?", [*f.values(), int(did)])
    return accounts(req)


@route("DELETE", r"/api/debts/(\d+)")
def delete_debt(req, did):
    with request_tx(req):
        archive_period(req, "debts", checked_record(req, "debts", did), True)
        req.conn.execute("UPDATE debts SET archived=1 WHERE id=?", (int(did),))
    return accounts(req)


@route("POST", r"/api/debts/(\d+)/balances")
def debt_balance(req, did):
    d = req.json()
    y, m = v_ym(d.get("year"), d.get("month"))
    with request_tx(req):
        checked_record(req, "debts", did)
        previous = req.conn.execute("SELECT balance FROM debt_balances WHERE debt_id=? AND year=? AND month=?",
                                    (did, y, m)).fetchone()
        if "before" not in d or d["before"] != (previous[0] if previous else None):
            raise ApiError(409, "Det avlästa saldot har ändrats. Öppna året på nytt och kontrollera beloppet.")
        if d.get("balance") is None:
            req.conn.execute("DELETE FROM debt_balances WHERE debt_id=? AND year=? AND month=?", (int(did), y, m))
        else:
            if not previous:
                require_active(req.conn, "debts", did, y)
            req.conn.execute("INSERT INTO debt_balances(debt_id, year, month, balance) VALUES(?,?,?,?) "
                             "ON CONFLICT(debt_id, year, month) DO UPDATE SET balance=excluded.balance",
                             (int(did), y, m, v_int(d["balance"], "Saldo")))
    return accounts(req)


# ---------- abonnemang & valuta ----------

SUB_FIELDS = {
    "name": lambda v: v_str(v, "Namn", 80) or (_ for _ in ()).throw(ApiError(400, "Namn saknas")),
    "category": lambda v: v_str(v, "Kategori", 60),
    "payment_group": lambda v: v_str(v, "Flik för konto eller kort", 40) or None,
    "cycle": lambda v: v if v in subs.CYCLES else (_ for _ in ()).throw(ApiError(400, "Ogiltig period")),
    "start_date": lambda v: v_date(v, "Startdatum", null=False),
    "end_date": lambda v: v_date(v, "Slutdatum"),
    "cancelled_on": lambda v: v_date(v, "Uppsagd"),
    "notice_days": lambda v: v_int(v or 0, "Uppsägningstid", 0, 400),
    "method": lambda v: v if v in calc.METHODS else (_ for _ in ()).throw(ApiError(400, "Ogiltigt betalningssätt")),
    "note": lambda v: v_str(v, "Anteckning", 500),
    "kind": lambda v: v if v in ("card_sub", "bill", "autogiro") else (_ for _ in ()).throw(ApiError(400, "Ogiltig typ")),
}


def _currency(v):
    if v not in subs.CURRENCIES:
        raise ApiError(400, "Valuta måste vara SEK, EUR, USD eller GBP")
    return v


def restart_candidates(conn, year, month, mo=None, items=None):
    """Tidigare månadsrader, aldrig framtida priser eller rader som styrs av avtal."""
    if items is None:
        mo, items = calc.load_month(conn, year, month)
    if not mo:
        return []
    def key(row):
        return planning.contract_name(row["label"])
    busy = {key(i) for i in items if i["kind"] in ("card_sub", "autogiro", "bill")
            and not calc.idle_subscription(i)}
    # Ett avtal har en egen återstart som bevarar avtalshistoriken.
    end = subs.month_bounds(year, month)[1].isoformat()
    busy.update(planning.contract_name(r[0]) for r in conn.execute(
        "SELECT name FROM subscriptions WHERE start_date<=?", (end,)))
    candidates = {}
    for item in items:
        if calc.idle_subscription(item) and key(item) not in busy:
            candidates.setdefault(key(item), (item, None))
    for row in conn.execute(
        "SELECT i.*, m.year, m.month FROM items i JOIN months m ON m.id=i.month_id "
        "WHERE i.kind='card_sub' AND i.subscription_id IS NULL AND (m.year,m.month)<(?,?) "
        "AND COALESCE(i.actual,i.budget)>0 ORDER BY m.year DESC,m.month DESC,i.id DESC", (year, month)):
        name = key(row)
        if name in busy:
            continue
        current, previous = candidates.get(name, (None, None))
        if previous is None:
            candidates[name] = (current, dict(row))
    result = []
    for current, previous in candidates.values():
        source = current or previous
        result.append(dict(label=source["label"], item_id=current["id"] if current else None,
                           previous=calc.eff(previous) if previous else None,
                           recurring=source["recurring"], method=source["method"], category=source["category"],
                           payment_group=source["payment_group"],
                           revision=planning.digest([mo["id"], year, month, current, previous])))
    return result


@route("POST", r"/api/month/(\d{4})/(\d{1,2})/restart-sub")
def restart_monthly_subscription(req, y, m):
    y, m = v_ym(y, m)
    data = req.json()
    amount = v_int(data.get("budget"), "Pris", 1)
    with request_tx(req):
        entry = next((e for e in restart_candidates(req.conn, y, m) if e["revision"] == data.get("revision")), None)
        if not entry:
            raise ApiError(409, "Abonnemanget har ändrats. Ladda om månaden innan du försöker igen.")
        fields = {"budget": amount, "kind": "card_sub"}
        item_details(req, fields)
        recurring = int(bool(data.get("recurring", entry["recurring"])))
        fx = fields.get("budget_fx")
        if entry["item_id"]:
            req.conn.execute("UPDATE items SET budget=?,budget_fx=?,recurring=? WHERE id=?",
                             (amount, fx, recurring, entry["item_id"]))
        else:
            mid, _ = db.get_or_create_month(req.conn, y, m)
            req.conn.execute("INSERT INTO items(month_id,kind,label,budget,budget_fx,recurring,series_key,method,category,payment_group) "
                             "VALUES(?,'card_sub',?,?,?,?,?,?,?,?)",
                             (mid, entry["label"], amount, fx, recurring, db.new_series(),
                              entry["method"], entry["category"], entry["payment_group"]))
    return month_payload(req.conn, y, m)


@route("GET", "/api/subscriptions")
def list_subs(req):
    from . import sub_status
    today = query_date(req, "today", dt.date.today())
    first = last = today
    if "month" in req.query:
        first, last = subs.month_bounds(*v_ym(req.query.get("year"), req.query["month"]))
        today = first
    booked = sub_status.rows_by_charge(req.conn)
    out = []
    for s in req.conn.execute("SELECT * FROM subscriptions ORDER BY name, start_date, id"):
        s = dict(s)
        if "month" in req.query and s["start_date"] > f"{first.year}-12-31":
            continue
        prices = [dict(p) for p in req.conn.execute("SELECT * FROM sub_prices WHERE sub_id=? ORDER BY valid_from", (s["id"],))]
        s["revision"] = planning.digest((s, prices))
        s["payment_tab"] = payment_tab(s)
        s["future"] = s["start_date"] > last.isoformat()
        charges = subs.charge_dates(s, first, last)
        single = s["cycle"] in sub_status.SINGLE
        # Ett engångsköp behåller priset från köpet även i senare månader.
        ref = charges[0] if charges else subs.parse_date(s["start_date"]) if single else max(first, subs.parse_date(s["start_date"]))
        matched = sub_status.rows_for(booked, s, ref) if charges or single else []
        s["state"] = sub_status.state(s, first, last, matched)
        s["active"] = s["state"] in ("active", "cancelled", "unpaid", "due")
        s["prices"] = prices
        s["current"] = subs.price_at(prices, ref)
        now = sub_status.quote(req.conn, prices, ref)
        s.update(current_sek=now["sek"], rate_source=now["rate_source"], rate_micro=now["rate_micro"], rate_date=now["rate_date"],
                 registered=sub_status.registered(req.conn, matched, now["sek"]))
        s["monthly_comparable"] = None if now["sek"] is None else subs.comparable_monthly(s["cycle"], now["sek"])
        nxt = subs.next_charge(s, today)
        s["next_year"] = None
        if "month" in req.query and nxt and nxt.year > first.year:
            # Inga belopp från nästa år. Året räcker för en länk dit.
            s["next_year"] = nxt.year if nxt.year <= 2200 else None
            nxt = None
        s["next_charge"] = nxt.isoformat() if nxt else None
        coming = sub_status.quote(req.conn, prices, nxt) if nxt else None
        s["next_sek"] = coming and coming["sek"]
        s["next_price_missing"] = bool(coming and coming["price_missing"])
        s["next_registered"] = sub_status.registered(req.conn, sub_status.rows_for(booked, s, nxt), s["next_sek"]) if nxt else None
        # Utan uppsägningstid finns ingen egen frist, precis som i kalendern.
        dl = subs.cancel_deadline(s, today) if s["notice_days"] else None
        s["cancel_deadline"] = dl.isoformat() if dl and ("month" not in req.query or dl.year <= first.year) else None
        # Förnyelsen kan ligga nästa år. Den visas som besked men räknas inte som årets betalning.
        missed = subs.missed_deadline(s, today)
        if missed:
            s["missed_deadline"], s["missed_renewal"] = (d.isoformat() for d in missed)
        out.append(s)
    running = [s for s in out if s["state"] in ("active", "cancelled")]
    known = [s["monthly_comparable"] for s in running if s["monthly_comparable"] is not None]
    result = {"subscriptions": out, "monthly_comparable_total": sum(known), "monthly_comparable_count": len(running),
              "monthly_comparable_missing": len(running) - len(known), "today": today.isoformat()}
    if "month" in req.query:
        result["history"] = subscription_history(req.conn, first.year)
        result["payment_groups"] = [r[0] for r in req.conn.execute(
            "SELECT payment_group FROM items WHERE payment_group IS NOT NULL "
            "UNION SELECT payment_group FROM subscriptions WHERE payment_group IS NOT NULL ORDER BY 1")]
    return result


def subscription_history(conn, year):
    """Visa bara registrerade månadsposter. Samma namn kan återkomma efter ett uppehåll."""
    groups = {}
    for item in conn.execute(
        "SELECT m.year, m.month, i.label, i.actual, i.budget, i.paid, i.kind, i.subscription_id, i.method, i.due_date FROM items i JOIN months m ON m.id=i.month_id "
        "WHERE m.year=? AND (i.kind='card_sub' OR i.subscription_id IS NOT NULL) ORDER BY m.month,i.id",
        (year,)):
        item = dict(item)
        if calc.idle_subscription(item):
            continue
        name = planning.contract_name(item["label"])
        row = groups.setdefault(name, {"name": item["label"], "months": [None] * 12})
        idx = item["month"] - 1
        if row["months"][idx] is None:
            row["months"][idx] = {"booked": 0, "plan": 0, "has_booked": False, "pending": False}
        cell = row["months"][idx]
        if calc.booked(item, item):
            cell["has_booked"] = True
            cell["booked"] += calc.eff(item)
        else:
            cell["pending"] = True
            cell["plan"] += calc.eff(item)
    return [groups[key] for key in sorted(groups)]


def validate_contract_period(row):
    last = row.get("end_date")
    if row.get("cancelled_on") and not last:
        raise ApiError(400, "Ange sista giltighetsdag så att framtida debiteringar upphör.")
    if last and last < row["start_date"]:
        raise ApiError(400, "Sista giltighetsdagen får inte ligga före första debiteringen.")


def guard_schedule(conn, new, old=None):
    """Stoppa nya överlapp mellan scheman med samma namn, oavsett grupp eller intervall.

    Ett överlapp som redan finns får ligga kvar eller krympa, så att en gammal dubblett går att avsluta.
    """
    name = planning.contract_name(new["name"])
    for other in db.rows(conn.execute("SELECT * FROM subscriptions ORDER BY id")):
        if (old and other["id"] == old["id"]) or planning.contract_name(other["name"]) != name:
            continue
        now = subs.overlap(new, other)
        before = (subs.overlap(old, other)
                  if old and planning.contract_name(old["name"]) == name else None)
        if now and not (before and before[0] <= now[0] and now[1] <= before[1]):
            period = other["start_date"] + " – " + (other["end_date"] or "tills vidare")
            raise ApiError(409, f"Det finns redan ett betalningsschema för {other['name']} under vald tid ({period}). "
                                "Avsluta det först, eller ge en separat tjänst ett eget namn.")


def move_start_price(conn, sid, old_start, new_start):
    """Startpriset följer med när första debiteringen rättas inom samma månad. Annars krävs ett eget pris."""
    first = conn.execute("SELECT * FROM sub_prices WHERE sub_id=? ORDER BY valid_from LIMIT 1", (sid,)).fetchone()
    if not first or first["valid_from"] <= new_start:
        return
    if first["valid_from"] == old_start and new_start[:7] == old_start[:7]:
        conn.execute("UPDATE sub_prices SET valid_from=? WHERE id=?", (new_start, first["id"]))
    elif new_start < old_start:
        raise ApiError(400, f"Pris saknas från {new_start}. Lägg först till ett pris som gäller från det datumet.")


@route("GET", r"/api/subscriptions/review/(\d{4})/(\d{1,2})")
def review_schedule(req, y, m):
    return schedule_review.preview(req.conn, *v_ym(y, m))[0]


@route("POST", r"/api/subscriptions/review/(\d{4})/(\d{1,2})")
def apply_schedule(req, y, m):
    data = req.json()
    with request_tx(req):
        try:
            return schedule_review.apply(req.conn, *v_ym(y, m), data.get("revision"), data.get("selected"))
        except ValueError as exc:
            raise ApiError(409, str(exc)) from exc


@route("POST", "/api/subscriptions")
def add_sub(req):
    d = req.json()
    f = clean(SUB_FIELDS, d)
    for k in ("name", "cycle", "start_date"):
        if not f.get(k):
            raise ApiError(400, "Namn, period och startdatum krävs")
    validate_contract_period(f)
    amount = v_int(d.get("amount"), "Pris", 0)
    cur = _currency(d.get("currency", "SEK"))
    with request_tx(req):
        if d.get("restart_of") is not None:
            original = req.conn.execute("SELECT * FROM subscriptions WHERE id=?",
                                        (v_int(d["restart_of"], "Betalningsschema", 1),)).fetchone()
            if not original or not original["end_date"] or f["start_date"] <= original["end_date"]:
                raise ApiError(409, "Den nya perioden måste börja efter föregående periods slut.")
            if planning.contract_name(f["name"]) != planning.contract_name(original["name"]):
                raise ApiError(409, "Behåll namnet vid återstart eller skapa ett nytt betalningsschema.")
        guard_schedule(req.conn, f)
        f["id"] = db.new_subscription_id(req.conn)
        sid = req.conn.execute(f"INSERT INTO subscriptions({', '.join(f)}) VALUES({', '.join('?' for _ in f)})",
                               list(f.values())).lastrowid
        req.conn.execute("INSERT INTO sub_prices(sub_id, valid_from, amount, currency) VALUES(?,?,?,?)",
                         (sid, f["start_date"], amount, cur))
        included = 0
        warnings = []
        period = d.get("include_period")
        if period is not None:
            if not isinstance(period, dict):
                raise ApiError(400, "Ogiltig månad.")
            dst = v_ym(period.get("year"), period.get("month"))
            mo, items = calc.load_month(req.conn, *dst)
            if not mo:
                raise ApiError(409, "Skapa månaden först eller spara enbart schemat.")
            try:
                charges = list(planning.charges(req.conn, dst, items, only_id=sid))
            except ValueError as exc:
                raise ApiError(400, str(exc)) from exc
            for row in charges:
                if planning.charge_conflict(req.conn, row, items, warnings):
                    continue
                planning.insert(req.conn, mo["id"], row)
                included += 1
    return dict(list_subs(req), included_count=included, warnings=warnings)


@route("PATCH", r"/api/subscriptions/(\d+)")
def patch_sub(req, sid):
    f = clean(SUB_FIELDS, req.json())
    if not f:
        raise ApiError(400, "Inget att uppdatera")
    with request_tx(req):
        old = dict(checked_record(req, "subscriptions", sid))
        new = {**old, **f}
        for key in ("name", "cycle", "start_date"):
            if not new[key]:
                raise ApiError(400, "Namn, period och startdatum krävs")
        validate_contract_period(new)
        guard_schedule(req.conn, new, old)
        if new["cycle"] != old["cycle"]:
            prices = db.rows(req.conn.execute("SELECT * FROM sub_prices WHERE sub_id=? ORDER BY valid_from", (sid,)))
            if len(prices) > 1 and req.json().get("confirmed_prices") != prices:
                raise ApiError(409, "Kontrollera priserna på nytt eller byt period på månadsposten.")
        if new["start_date"] != old["start_date"]:
            move_start_price(req.conn, old["id"], old["start_date"], new["start_date"])
            f["anchor_day"] = None  # Ett nytt startdatum väljer också ny debiteringsdag.
        req.conn.execute(f"UPDATE subscriptions SET {', '.join(k + '=?' for k in f)} WHERE id=?", [*f.values(), int(sid)])
    return list_subs(req)


@route("DELETE", r"/api/subscriptions/(\d+)")
def delete_sub(req, sid):
    with request_tx(req):
        checked_record(req, "subscriptions", sid)
        db.mark_series_ids(req.conn, "sub")
        req.conn.execute("DELETE FROM subscriptions WHERE id=?", (int(sid),))
    return list_subs(req)


@route("POST", r"/api/subscriptions/(\d+)/prices")
def add_price(req, sid):
    """Prisändring från ett datum. Redan bokförda månadsposter påverkas inte."""
    d = req.json()
    vf = v_date(d.get("valid_from"), "Gäller från", null=False)
    amount = v_int(d.get("amount"), "Pris", 0)
    cur = _currency(d.get("currency", "SEK"))
    with request_tx(req):
        checked_record(req, "subscriptions", sid)
        req.conn.execute("INSERT INTO sub_prices(sub_id, valid_from, amount, currency) VALUES(?,?,?,?) "
                         "ON CONFLICT(sub_id, valid_from) DO UPDATE SET amount=excluded.amount, currency=excluded.currency",
                         (int(sid), vf, amount, cur))
    return list_subs(req)


@route("DELETE", r"/api/sub-prices/(\d+)")
def delete_price(req, pid):
    with request_tx(req):
        r = req.conn.execute("SELECT p.*, s.start_date FROM sub_prices p JOIN subscriptions s ON s.id=p.sub_id "
                             "WHERE p.id=?", (int(pid),)).fetchone()
        if not r:
            raise ApiError(404, "Priset har tagits bort. Ladda om sidan.")
        checked_record(req, "subscriptions", r["sub_id"])
        following = req.conn.execute("SELECT MIN(valid_from) FROM sub_prices WHERE sub_id=? AND id!=?",
                                     (r["sub_id"], r["id"])).fetchone()[0]
        if not following:
            raise ApiError(400, "Abonnemanget måste ha minst ett pris")
        if r["valid_from"] < following and following > r["start_date"]:
            raise ApiError(400, f"Priset behövs för tiden före {following}. Spara ett nytt pris från "
                                f"{r['valid_from']} om beloppet är fel.")
        req.conn.execute("DELETE FROM sub_prices WHERE id=?", (int(pid),))
    return list_subs(req)


@route("GET", "/api/subscriptions/calendar")
def sub_calendar(req):
    from . import sub_status
    start = query_date(req, "from", dt.date.today().replace(day=1))
    value = req.query.get("months", "12")
    if not re.fullmatch(r"[0-9]{1,2}", value) or not 1 <= int(value) <= 24:
        raise ApiError(400, "Välj mellan 1 och 24 månader.")
    n = int(value)
    end = subs.add_months(start, n) - dt.timedelta(days=1)
    booked = sub_status.rows_by_charge(req.conn)
    events = []
    for s in req.conn.execute("SELECT * FROM subscriptions"):
        s = dict(s)
        prices = [dict(p) for p in req.conn.execute("SELECT * FROM sub_prices WHERE sub_id=?", (s["id"],))]
        for d in subs.charge_dates(s, start, end):
            now = sub_status.quote(req.conn, prices, d)
            events.append({"date": d.isoformat(), "type": "charge", "sub_id": s["id"], "name": s["name"], "cycle": s["cycle"], **now,
                           "registered": sub_status.registered(req.conn, sub_status.rows_for(booked, s, d), now["sek"])})
        if s["notice_days"]:
            for dl in subs.cancel_deadlines(s, start, end):
                events.append({"date": dl.isoformat(), "type": "cancel_deadline", "sub_id": s["id"],
                               "name": s["name"]})
        if s["end_date"] and start.isoformat() <= s["end_date"] <= end.isoformat():
            events.append({"date": s["end_date"], "type": "ends", "sub_id": s["id"], "name": s["name"]})
    events.sort(key=lambda e: (e["date"], e["name"]))
    return {"from": start.isoformat(), "to": end.isoformat(), "events": events}


@route("GET", "/api/fx")
def fx_list(req):
    rates = [dict(r) for r in req.conn.execute("SELECT * FROM fx_rates ORDER BY currency, date DESC")]
    fb = {c: int(db.get_setting(req.conn, f"fx_fallback_{c}", "0") or 0) for c in ("EUR", "USD", "GBP")}
    return {"rates": rates, "fallback": fb, "auto_enabled": db.get_setting(req.conn, "fx_auto_enabled") == "1",
            "auto_url": db.get_setting(req.conn, "fx_auto_url", "")}


@route("POST", "/api/fx")
def fx_add(req):
    d = req.json()
    cur = _currency(d.get("currency"))
    if cur == "SEK":
        raise ApiError(400, "SEK har alltid kurs 1")
    date = v_date(d.get("date"), "Datum", null=False)
    rate = v_int(d.get("rate_micro"), "Kurs", 1, 10**10)
    with request_tx(req):
        ex = req.conn.execute("SELECT * FROM fx_rates WHERE currency=? AND date=?", (cur, date)).fetchone()
        if ex and ex["locked"]:
            if ex["source"] == "reserv":
                raise ApiError(409, "Dagens reservkurs är låst för en tidigare betalning. "
                                    "En ordinarie kurs från ett tidigare datum har företräde vid nya beräkningar.")
            raise ApiError(409, "Kursen är låst eftersom den använts i historiska poster")
        req.conn.execute("INSERT INTO fx_rates(currency, date, rate_micro, source) VALUES(?,?,?, 'manual') "
                         "ON CONFLICT(currency, date) DO UPDATE SET rate_micro=excluded.rate_micro, source='manual'",
                         (cur, date, rate))
    return fx_list(req)


@route("DELETE", r"/api/fx/(\d+)")
def fx_delete(req, rid):
    with request_tx(req):
        r = req.conn.execute("SELECT locked FROM fx_rates WHERE id=?", (int(rid),)).fetchone()
        if r and r["locked"]:
            raise ApiError(409, "Kursen är låst eftersom den använts i historiska poster")
        req.conn.execute("DELETE FROM fx_rates WHERE id=?", (int(rid),))
    return fx_list(req)


@route("POST", "/api/fx/auto")
def fx_auto(req):
    """Automatisk kursuppdatering – körs bara om användaren aktiverat den och angett en adress."""
    if db.get_setting(req.conn, "fx_auto_enabled") != "1":
        raise ApiError(400, "Automatisk uppdatering är avstängd i inställningarna.")
    url = db.get_setting(req.conn, "fx_auto_url", "")
    if not re.match(r"^https://", url or ""):
        raise ApiError(400, "Ange en https-adress till kurstjänsten.")
    fetch = AUTO_FX_FETCHER or _fetch_json
    try:
        today = dt.date.today()
        date, rates = subs.parse_auto_rates(fetch(url), today)
        date = date or today.isoformat()
    except fx_quote.PayloadError as e:
        raise ApiError(502, f"{e} Inga kurser sparades.")
    except Exception as e:
        raise ApiError(502, f"Kunde inte hämta kurser ({type(e).__name__}). Reservkursen används.")
    if not rates:
        raise ApiError(502, "Kurstjänsten svarade utan giltiga kurser. Inga kurser sparades.")
    n = 0
    with request_tx(req):
        for cur, rate in rates.items():
            ex = req.conn.execute("SELECT locked FROM fx_rates WHERE currency=? AND date=?", (cur, date)).fetchone()
            if ex and ex["locked"]:
                continue
            req.conn.execute("INSERT INTO fx_rates(currency, date, rate_micro, source) VALUES(?,?,?,'auto') "
                             "ON CONFLICT(currency, date) DO UPDATE SET rate_micro=excluded.rate_micro, source='auto'",
                             (cur, date, rate))
            n += 1
    out = fx_list(req)
    out["updated"] = n
    return out


def _fetch_json(url):
    import urllib.request
    with urllib.request.urlopen(url, timeout=10) as r:  # noqa: S310 (endast https, valt av användaren)
        return json.loads(r.read(1_000_000))


# ---------- inställningar & aviseringar ----------

SETTING_KEYS = {
    "fx_input_enabled": lambda v: "1" if v in (True,"1",1) else "0",
    "fx_fallback_EUR": lambda v: str(v_int(int(v), "Reservkurs EUR", 1, 10**10)),
    "fx_fallback_USD": lambda v: str(v_int(int(v), "Reservkurs USD", 1, 10**10)),
    "fx_fallback_GBP": lambda v: str(v_int(int(v), "Reservkurs GBP", 1, 10**10)),
    "fx_auto_enabled": lambda v: "1" if v in (True, "1", 1) else "0",
    "fx_auto_url": lambda v: v_str(v, "Adress", 300),
    "weeks_per_month": lambda v: str(v_int(int(v), "Veckor", 1, 6)),
    "notify_ha_enabled": lambda v: "1" if v in (True, "1", 1) else "0",
    "notify_ha_url": lambda v: v_str(v, "Home Assistant-adress", 300),
    "notify_ha_entity": lambda v: v_str(v, "Notify-tjänst", 100),
    "notify_tg_enabled": lambda v: "1" if v in (True, "1", 1) else "0",
    "notify_tg_chat": lambda v: v_str(v, "Chat-id", 60),
    "notify_days_before": lambda v: str(v_int(int(v), "Dagar", 0, 60)),
}


@route("GET", "/api/settings")
def get_settings(req):
    return {"settings": {r["key"]: r["value"] for r in req.conn.execute("SELECT * FROM settings")
                         if r["key"] in SETTING_KEYS}}


@route("PATCH", "/api/settings")
def patch_settings(req):
    d = req.json()
    try:
        vals = {k: SETTING_KEYS[k](v) for k, v in d.items() if k in SETTING_KEYS}
    except (TypeError, ValueError):
        raise ApiError(400, "Ogiltigt värde")
    with request_tx(req):
        before = d.get("_before")
        for k, v in vals.items():
            if not isinstance(before, dict) or k not in before or before[k] != db.get_setting(req.conn, k):
                raise ApiError(409, "Inställningen har ändrats. Ladda om sidan och kontrollera det nya värdet.")
            req.conn.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, v))
        updated = get_settings(req)["settings"]
    if any(k.startswith("fx_") for k in vals):
        fx_quote.clear_cache()
    return {"settings": updated}


@route("GET", "/api/notify/preview")
def notify_preview(req):
    today = query_date(req, "today")
    return notify.preview(req.conn, today)


# ---------- kalkyler ----------

@route("GET", "/api/calcs")
def list_calcs(req):
    out = []
    for r in req.conn.execute("SELECT * FROM calcs ORDER BY type, name"):
        r = dict(r)
        r["revision"] = planning.digest(r)
        r["params"] = json.loads(r["params"])
        try:
            r["preview"] = calc.calc_preview(r["type"], r["params"])
        except ValueError as e:
            r["preview"] = {"error": str(e)}
        out.append(r)
    return {"calcs": out}


def _calc_body(d):
    t = d.get("type")
    if t not in ("underhall", "boende", "parkering", "fordon", "fri"):
        raise ApiError(400, "Okänd kalkyltyp")
    params = d.get("params") or {}
    if not isinstance(params, dict) or len(json.dumps(params)) > 50000:
        raise ApiError(400, "Ogiltiga parametrar")
    try:
        prev = calc.calc_preview(t, params)
    except ValueError as e:
        raise ApiError(400, str(e))
    return t, v_str(d.get("name") or "Kalkyl", "Namn", 80), params, prev


@route("POST", "/api/calcs/preview")
def calc_prev(req):
    _t, _n, _p, prev = _calc_body(req.json())
    return prev


@route("POST", "/api/calcs")
def add_calc(req):
    t, name, params, _ = _calc_body(req.json())
    with request_tx(req):
        req.conn.execute("INSERT INTO calcs(id, type, name, params) VALUES(?,?,?,?)",
                         (db.new_calc_id(req.conn), t, name, json.dumps(params)))
    return list_calcs(req)


@route("PATCH", r"/api/calcs/(\d+)")
def patch_calc(req, cid):
    t, name, params, _ = _calc_body(req.json())
    with request_tx(req):
        checked_record(req, "calcs", cid)
        req.conn.execute("UPDATE calcs SET type=?, name=?, params=?, updated=CURRENT_TIMESTAMP WHERE id=?",
                         (t, name, json.dumps(params), int(cid)))
    return list_calcs(req)


@route("DELETE", r"/api/calcs/(\d+)")
def delete_calc(req, cid):
    with request_tx(req):
        checked_record(req, "calcs", cid)
        req.conn.execute("DELETE FROM calcs WHERE id=?", (int(cid),))
    return list_calcs(req)


@route("POST", r"/api/calcs/(\d+)/book")
def book_calc(req, cid):
    """Bokför kalkylens resultat som en post i vald månad (efter förhandsgranskning)."""
    d = req.json()
    y, m = v_ym(d.get("year"), d.get("month"))
    kind = d.get("kind", "bill")
    if kind not in calc.INCOME_KINDS + calc.BILL_KINDS:
        raise ApiError(400, "Ogiltig posttyp")
    with request_tx(req):
        r = checked_record(req, "calcs", cid)
        try:
            prev = calc.calc_preview(r["type"], json.loads(r["params"]))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        if d.get("expected_total") is not None and d["expected_total"] != prev["total"]:
            raise ApiError(409, "Kalkylen har ändrats sedan förhandsgranskningen. Granska igen.")
        mid, _ = db.get_or_create_month(req.conn, y, m)
        existing = db.rows(req.conn.execute(
            "SELECT id, label, budget, actual, paid FROM items WHERE month_id=? AND series_key=? ORDER BY id",
            (mid, f"calc-{r['id']}")))
        if d.get("confirmed_rows", []) != existing:
            raise ApiError(409, "Kalkylen är redan bokförd i den valda månaden.",
                           {"existing_rows": existing})
        req.conn.execute("INSERT INTO items(month_id, kind, label, category, budget, note, recurring, series_key) "
                         "VALUES(?,?,?,?,?,?,1,?)", (mid, kind, v_str(d.get("label") or r["name"], "Benämning", 120),
                                                     "Kalkyl", prev["total"], f"Från kalkyl: {r['name']}. {prev['text']}",
                                                     f"calc-{r['id']}"))
    return month_payload(req.conn, y, m)


# ---------- import / export ----------

def import_revision(conn, year):
    # Även konton och lån utan aktuellt årssaldo kan vara mål för importen.
    links = planning.digest([db.rows(conn.execute("SELECT id,name,kind,purpose,archived FROM accounts ORDER BY id")),
                             db.rows(conn.execute("SELECT id,name,archived FROM debts ORDER BY id"))])
    statuses = db.rows(conn.execute(
        "SELECT m.month,p.value FROM months m JOIN meta p ON p.key='month-status-'||m.id "
        "WHERE m.year=? ORDER BY m.month", (year,)))
    return xlsx_import.import_state(conn, year), xlsx_import.item_state(conn, year), links, statuses


def _purge_imports():
    now = time.time()
    with _imports_lock:
        for k in [k for k, v in _imports.items() if now - v["t"] > IMPORT_TTL]:
            del _imports[k]


@route("POST", "/api/import/preview")
def import_preview(req):
    _purge_imports()
    data = req.body_bytes(MAX_UPLOAD)
    if not data:
        raise ApiError(400, "Filen är tom. Välj en Excel-fil.")
    fname = os.path.basename(req.query.get("filename", "fil.xlsx"))[:120]
    if not fname.lower().endswith((".xlsx", ".xlsm")):
        raise ApiError(400, "Endast .xlsx-filer kan importeras.")
    year, _ = v_ym(req.query.get("year", dt.date.today().year), 1)
    mapping = None
    if req.query.get("mapping"):
        try:
            mapping = json.loads(req.query["mapping"])
        except ValueError:
            raise ApiError(400, "Mappningen är inte giltig JSON")
    revision = import_revision(req.conn, year)
    try:
        p = xlsx_import.analyze(data, year, mapping, fname, req.conn)
    except xlsx_import.ImportFailure as e:
        raise ApiError(400, str(e))
    token = secrets.token_urlsafe(16)
    with _imports_lock:
        _imports[token] = {"t": time.time(), "preview": p, "revision":revision, "user": req.session["user_id"]}
    out = xlsx_import.public_preview(p)
    out["token"] = token
    return out


def import_decisions(p, d):
    dec = d.get("decisions") or {}
    if not isinstance(dec, dict) or any(not isinstance(v, str) for v in dec.values()):
        raise ApiError(400, "Ogiltiga val")
    valid = {f["id"]: {o["value"] for o in f["options"]} for f in p["flags"]}
    for k, v in dec.items():
        if k not in valid or (valid[k] and v not in valid[k]):
            raise ApiError(400, f"Ogiltigt val för {k}")
    return dec


@route("POST", "/api/import/compare")
def import_compare(req):
    """Räkna om jämförelsen med användarens val (utan att spara)."""
    _purge_imports()
    d = req.json()
    with _imports_lock:
        st = _imports.get(d.get("token"))
    if not st or st["user"] != req.session["user_id"]:
        raise ApiError(410, "Förhandsgranskningen har gått ut. Ladda upp filen igen.")
    # Två samtidiga jämförelser får inte skriva i samma månadsförslag.
    base = st["preview"]
    p = {**base, "months": [dict(m) for m in base["months"]]}
    dec = {**{f["id"]: f["default"] for f in p["flags"]}, **import_decisions(p, d)}
    xlsx_import._attach_comparison(p, dec)
    return {"months": [{"month": m["month"], "comparison": m["comparison"], "proposal": m["proposal"]}
                       for m in p["months"]]}


@route("POST", "/api/import/commit")
def import_commit(req):
    _purge_imports()
    d = req.json()
    with _imports_lock:
        st = _imports.get(d.get("token"))
    if not st or st["user"] != req.session["user_id"]:
        raise ApiError(410, "Förhandsgranskningen har gått ut. Ladda upp filen igen.")
    p = st["preview"]
    dec = import_decisions(p, d)
    strategies = d.get("strategies") or {}
    if not isinstance(strategies, dict) or any(v not in ("skip", "merge", "replace") for v in strategies.values()):
        raise ApiError(400, "Ogiltig strategi")
    with request_tx(req):
        dup = req.conn.execute("SELECT id FROM import_batches WHERE file_sha256=? AND undone=0",
                               (p["sha256"],)).fetchone()
        if dup and not d.get("allow_duplicate"):
            raise ApiError(409, "Samma fil är redan importerad. Ångra den tidigare importen eller bekräfta dubblett.",
                           {"duplicate_of": dup["id"]})
        if st["revision"] != import_revision(req.conn, p["year"]):
            raise ApiError(409, "Underlaget ändrades efter förhandsgranskningen. Läs in filen igen.")
        # Kontrollera aktuella val även för klienter som utelämnar en fråga.
        chosen = {**{f["id"]: f["default"] for f in p["flags"]}, **dec}
        months = {m["sheet"]: m for m in p["months"]}
        for flag in p["flags"]:
            kind, answer = flag["type"], chosen[flag["id"]]
            if kind == "year_mismatch" and answer != "accept":
                raise ApiError(400, "Granska och bekräfta valet. " + flag["text"])
            if kind not in ("replace_loss", "replace_links", "merge_field"):
                continue
            mode = strategies.get(str(flag["data"]["month"]))
            if kind == "merge_field":
                if mode == "merge" and answer == xlsx_import.STOP:
                    raise ApiError(400, "Välj belopp. " + flag["text"])
            elif mode == "replace" and answer != "accept":
                plan = xlsx_import._planned(p, months[flag["sheet"]], chosen)
                if (plan["replace"] or {}).get("losses"):
                    raise ApiError(400, "Granska och bekräfta valet. " + flag["text"])
        if "replace" in strategies.values():
            checked_backup("foreersattning")
        try:
            batch, summary = xlsx_import.commit(req.conn, p, dec, strategies)
        except xlsx_import.ImportFailure as exc:
            raise ApiError(400,str(exc))
    with _imports_lock:
        _imports.pop(d.get("token"), None)
    return {"batch": batch, "summary": summary}


@route("GET", "/api/imports")
def list_imports(req):
    out = []
    for r in req.conn.execute("SELECT id, file_sha256, filename, year, created, undone, summary FROM import_batches ORDER BY id DESC"):
        r = dict(r)
        r["summary"] = json.loads(r["summary"] or "{}")
        r["sheets"] = [x[0] for x in req.conn.execute("SELECT name FROM supplementary_sheets WHERE import_batch=?", (r["id"],))]
        out.append(r)
    return {"imports": out, "mapping": xlsx_import.DEFAULT_MAPPING}


@route("POST", r"/api/imports/(\d+)/undo")
def undo_import(req, bid):
    with request_tx(req):
        try:
            xlsx_import.undo(req.conn, int(bid))
        except xlsx_import.UndoConflict as e:
            raise ApiError(409, str(e))
        except xlsx_import.ImportFailure as e:
            raise ApiError(400, str(e))
    return list_imports(req)


@route("GET", r"/api/imports/(\d+)/sheets/(.+)")
def supp_sheet(req, bid, name):
    name = urllib.parse.unquote(name)
    r = req.conn.execute("SELECT cells FROM supplementary_sheets WHERE import_batch=? AND name=?", (int(bid), name)).fetchone()
    if not r:
        raise ApiError(404, "Bladet finns inte")
    sheet = json.loads(r["cells"])
    for cell in sheet.get("cells", []):
        if "ore" not in cell:  # gamla importer utan förberäknat belopp
            cell.update(xlsx_import._ore(cell.get("v")))
    return {"name": name, **sheet}


@route("GET", r"/api/export/(\d{4})\.xlsx")
def export_xlsx(req, y):
    year, _ = v_ym(y, 1)
    data, warnings, notes = xlsx_export.build_report(req.conn, year)
    headers = {}
    if warnings:
        headers["X-KronSynq-Export-Warning"] = "1"
    if notes:
        headers["X-KronSynq-Export-Notes"] = str(len(notes))
    return Raw(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
               f"kronsynq-{y}.xlsx", headers=headers)


# ---------- säkerhetskopior ----------

@route("GET", "/api/backup-schedule")
def schedule_status(req):
    try:
        return backup_schedule.status()
    except (OSError, sqlite3.Error, ValueError):
        raise ApiError(503, backup_schedule.STATE_ERROR)


@route("POST", "/api/backup-schedule/preview")
@route("POST", "/api/backup-schedule")
def change_schedule(req):
    data = req.json()
    try:
        cfg = backup_schedule.options(data.get("settings"))
        revision = data.get("revision")
        if urllib.parse.urlsplit(req.path).path.endswith("/preview"):
            return backup_schedule.preview(cfg, revision)
        with db.WRITE_LOCK:
            recheck_session(req)
            if cfg["keep"]:
                require_password(req, data.get("password"))
            return backup_schedule.save(cfg, revision, data.get("token"))
    except backup_schedule.ScheduleError as e:
        raise ApiError(400, str(e))
    except OSError:
        raise ApiError(503, backup_schedule.STORAGE_ERROR)
    except (sqlite3.Error, ValueError):
        raise ApiError(503, backup_schedule.STATE_ERROR)


@route("GET", "/api/backups")
def get_backups(req):
    return backup.overview()


@route("POST", "/api/backups")
def make_backup(req):
    req.json()
    with db.WRITE_LOCK:
        recheck_session(req)
        name = checked_backup("")
        with request_tx(req):
            db.audit(req.conn, "backup", name)
    return {"name": name, **backup.overview()}


@route("POST", "/api/backups/check")
def check_backup_dir(req):
    req.json()
    try:
        return backup.check_directory()
    except OSError:
        raise ApiError(503, "Skriv- och läsprovet misslyckades. Kontrollera montering, behörigheter och ledigt utrymme.")


@route("GET", r"/api/backups/([\w.-]+)")
def download_backup(req, name):
    try:
        with backup.FILE_LOCK, open(backup.backup_path(name, req.query.get("source"), req.query.get("revision")), "rb") as f:
            return Raw(f.read(), "application/vnd.sqlite3", name)
    except (ValueError, OSError):
        raise ApiError(404, "Säkerhetskopian finns inte")


@route("DELETE", r"/api/backups/([\w.-]+)")
def remove_backup(req, name):
    data = req.json()
    require_password(req, data.get("password"))
    try:
        with request_tx(req):
            db.audit(req.conn, "delete_backup", name)
            backup.delete_backup(name, data.get("revision"), req.query.get("source"))
    except FileNotFoundError:
        raise ApiError(404, "Säkerhetskopian finns inte")
    except ValueError as e:
        raise ApiError(409, str(e))
    except OSError:
        raise ApiError(500, "Kunde inte ta bort säkerhetskopian. Kontrollera filrättigheterna.")
    return backup.overview()


@route("POST", r"/api/backups/([\w.-]+)/(preview|restore)")
def restore_backup(req, name, action):
    data = req.json()
    preview = action == "preview"
    def selected():
        if not data.get("revision"):
            raise ApiError(409, "Ladda om listan och välj en säkerhetskopia.")
        return backup.backup_path(name, req.query.get("source"), data["revision"])
    try:
        if preview:
            with backup.FILE_LOCK:
                recheck_session(req)
                return backup.restore_from_path(selected(), preview=True)
        with db.WRITE_LOCK:
            recheck_session(req)
            require_password(req, data.get("password"))
            with backup.FILE_LOCK:
                pre = backup.restore_from_path(selected(), expected=data.get("token") or "")
    except FileNotFoundError:
        raise ApiError(404, "Säkerhetskopian finns inte")
    except ValueError as e:
        raise ApiError(400, str(e))
    except (OSError, sqlite3.Error):
        raise ApiError(503, "Återställningen avbröts. Kontrollera kopiemappen och ledigt utrymme.")
    req.set_cookie("", clear=True)
    return {"ok": True, "pre_restore_backup": pre, "relogin": True}


@route("POST", "/api/restore-preview")
def preview_upload(req):
    data = req.body_bytes(backup.MAX_BACKUP)
    recheck_session(req)
    try:
        return backup.restore_from_bytes(data, preview=True)
    except ValueError as e:
        raise ApiError(400, str(e))
    except (OSError, sqlite3.Error):
        raise ApiError(503, "Kopian kunde inte granskas. Kontrollera ledigt utrymme.")


@route("POST", "/api/restore-upload")
def restore_upload(req):
    if req.headers.get("X-KronSynq-Upload") == "1":
        # Första raden är ett JSON-kodat lösenord i UTF-8. Resten är binär.
        body = req.body_bytes(backup.MAX_BACKUP + 4096)
        end = body.find(b"\n", 0, 4096)
        try:
            if end < 0:
                raise ValueError
            pw = json.loads(body[:end].decode("utf-8"))
            if not isinstance(pw, str) or len(pw) > 256:
                raise ValueError
            pw.encode("utf-8")
        except (ValueError, RecursionError):
            raise ApiError(400, "Ogiltig bekräftelse.")
        data = body[end+1:]
    else:
        pw = req.headers.get("X-Confirm-Password")
        data = req.body_bytes(backup.MAX_BACKUP)
    try:
        with db.WRITE_LOCK:
            recheck_session(req)
            require_password(req, pw)
            pre = backup.restore_from_bytes(data, expected=req.headers.get("X-KronSynq-Preview", ""))
    except ValueError as e:
        raise ApiError(400, str(e))
    except (OSError, sqlite3.Error):
        raise ApiError(503, "Återställningen avbröts. Kontrollera kopiemappen och ledigt utrymme.")
    req.set_cookie("", clear=True)
    return {"ok": True, "pre_restore_backup": pre, "relogin": True}


# ---------- HTTP ----------

CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; "
       "font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


class Handler(BaseHTTPRequestHandler):
    server_version = "MinEkonomi"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 60  # Avbryt en anslutning som slutat sända.

    def log_message(self, fmt, *args):
        if os.environ.get("ACCESS_LOG") == "1":
            sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    # hjälp
    def json(self):
        if self._json is None:
            raw = self.body_bytes(MAX_JSON)
            if not raw:
                self._json = {}
            else:
                try:
                    self._json = json.loads(raw)
                except ValueError:
                    raise ApiError(400, "Ogiltig JSON")
                if not isinstance(self._json, dict):
                    raise ApiError(400, "JSON-objekt förväntas")
        return self._json

    def body_bytes(self, limit):
        if self._body is None:
            lengths = self.headers.get_all("Content-Length", ["0"])
            if ("Transfer-Encoding" in self.headers or len(lengths) != 1
                    or not re.fullmatch(r"[0-9]{1,19}", lengths[0])):
                self.close_connection = True
                raise ApiError(400, "Ogiltig storlek på överföringen.")
            n = int(lengths[0])
            if n > limit:
                raise ApiError(413, f"Överföringen är för stor. Högst {limit // (1024 * 1024)} MiB.")
            try:
                data = self.rfile.read(n) if n else b""
            except TimeoutError:
                self.close_connection = True
                raise ApiError(408, "Överföringen stannade. Försök igen.")
            if len(data) != n:
                self.close_connection = True
                raise ApiError(400, "Överföringen avbröts. Försök igen.")
            self._body = data
        return self._body

    def set_cookie(self, token, clear=False):
        secure = os.environ.get("COOKIE_SECURE") == "1" or self.headers.get("X-Forwarded-Proto") == "https"
        c = f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict"
        if secure:
            c += "; Secure"
        c += "; Max-Age=0" if clear else f"; Max-Age={security.SESSION_MAX}"
        self._cookies.append(c)

    def _send(self, status, body, ctype, extra=None):
        self.send_response(status)
        # Återanvänd aldrig en anslutning med oläst kropp, t.ex. efter ett tidigt felsvar.
        if self._body is None and ("Transfer-Encoding" in self.headers
                                   or self.headers.get_all("Content-Length", ["0"]) != ["0"]):
            self.send_header("Connection", "close")
            self.close_connection = True
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        for c in self._cookies:
            self.send_header("Set-Cookie", c)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        try:
            self.end_headers()
            if self.command != "HEAD":
                # Tidsgränsen gäller ett block i taget även vid långsam hämtning.
                view = memoryview(body)
                for pos in range(0, len(view), 65536):
                    self.wfile.write(view[pos:pos + 65536])
        except OSError:
            # Webbläsaren kan lämna vyn medan svaret skickas. Skicka inte ett nytt felsvar.
            self.close_connection = True

    def _json_out(self, status, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _static(self, path):
        if path in ("/", "/index.html"):
            path = "/index.html"
        rel = os.path.normpath(path.lstrip("/"))
        if rel.startswith("..") or os.path.isabs(rel):
            return self._json_out(404, {"error": "Hittades inte"})
        full = os.path.join(STATIC, rel)
        if not os.path.isfile(full):
            full = os.path.join(STATIC, "index.html")  # SPA
        with open(full, "rb") as f:
            body = f.read()
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, body, ctype)

    def _dispatch(self):
        self._json, self._body, self._cookies = None, None, []
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        self.query = {k: v[-1] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        if not path.startswith("/api/"):
            if self.command not in ("GET", "HEAD"):
                return self._json_out(405, {"error": "Metoden stöds inte"})
            return self._static(path)
        if path == "/api/health" and self.command in ("GET", "HEAD"):
            if health():
                return self._json_out(200, {"ok": True})
            return self._json_out(503, {"ok": False, "error": "Databasen kan inte läsas."})
        conn = db.connect()
        self.conn = conn
        try:
            cookies = SimpleCookie(self.headers.get("Cookie") or "")
            self.token = cookies[COOKIE].value if COOKIE in cookies else None
            self.session = security.get_session(conn, self.token) if self.token else None
            for method, rx, fn, auth in ROUTES:
                if method != self.command:
                    continue
                m = rx.match(path)
                if not m:
                    continue
                if self.command != "GET":
                    origin = self.headers.get("Origin")
                    if origin and urllib.parse.urlsplit(origin).netloc != self.headers.get("Host"):
                        raise ApiError(403, "Otillåten källa")
                if auth:
                    if not self.session:
                        raise ApiError(401, "Inloggning krävs")
                    if self.command != "GET" and not security.check_csrf(self.session, self.headers.get("X-CSRF-Token")):
                        raise ApiError(403, "Ogiltig CSRF-token")
                elif self.command != "GET" and fn not in (setup, login):
                    pass
                # Begränsa numeriska sökvägsparametrar innan de skickas till SQLite.
                for part in m.groups():
                    if part.isdecimal() and (len(part) > 19 or int(part) > 2**63 - 1):
                        raise ApiError(400, "Ogiltigt id.")
                res = fn(self, *m.groups())
                if isinstance(res, Raw):
                    extra = dict(res.headers)
                    if res.filename:
                        extra["Content-Disposition"] = f'attachment; filename="{res.filename}"'
                    return self._send(res.status, res.body, res.ctype, extra)
                return self._json_out(200, res)
            return self._json_out(404, {"error": "Hittades inte"})
        except ApiError as e:
            return self._json_out(e.status, {"error": e.msg, **e.extra})
        except Exception:
            traceback.print_exc()
            return self._json_out(500, {"error": "Internt fel. Inga ändringar sparades."})
        finally:
            conn.close()

    def do_GET(self):
        self._dispatch()

    def do_HEAD(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def do_PATCH(self):
        self._dispatch()

    def do_DELETE(self):
        self._dispatch()


def make_server(host="127.0.0.1", port=8080):
    backup.remember_mount()
    db.init_db()
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    return httpd


def main():
    os.umask(0o077)
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8080"))
    httpd = make_server(host, port)
    stop = threading.Event()
    scheduler = threading.Thread(target=backup_schedule.worker, args=(stop,), name="kopior", daemon=True)
    scheduler.start()
    # HTTPServer.shutdown måste anropas från en annan tråd än serve_forever.
    def terminate(signum, frame):
        stop.set()
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, terminate)
    print(f"KronSynq kör på http://{host}:{httpd.server_address[1]} (data: {db.data_dir()})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        scheduler.join(timeout=5)
        httpd.server_close()


if __name__ == "__main__":
    main()
