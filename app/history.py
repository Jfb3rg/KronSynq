"""Lokal ångring per startmånad. Anrop som skriver ingår i ändringens transaktion."""
import json
import secrets

from . import calc, db, planning

LIMIT = 10
CLEAR = ("reset", "remove")
LABELS = {"schedule": "Ändrade abonnemangsrader", "reset": "Nollställda betalningar", "remove": "Borttagen månadsbudget",
          "forward": "Ändring framåt", "edit": "Ändrad post", "add": "Ny post",
          "delete": "Borttagen post", "month": "Ändrad månadsuppgift", "status": "Ändrad månadsstatus"}


def key(period):
    return "history-%d-%d" % tuple(period)


def value(conn, name):
    row = conn.execute("SELECT value FROM meta WHERE key=?", (name,)).fetchone()
    return row[0] if row else None


def put(conn, name, data):
    if data is None:
        conn.execute("DELETE FROM meta WHERE key=?", (name,))
    else:
        conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (name, data))


def snapshot(conn, period):
    month, rows = calc.load_month(conn, *period)
    # Tomma fliknamn ska ge samma historik som före uppgraderingen.
    for row in rows:
        if row.get("payment_group") is None:
            row.pop("payment_group", None)
    checks = db.rows(conn.execute("SELECT * FROM reserve_checks WHERE year=? AND month=? ORDER BY account_id", period))
    transfers = db.rows(conn.execute(
        "SELECT * FROM account_transfers WHERE year=? AND month=? ORDER BY id", period))
    # Tomma månader ska behålla sina kontrollsummor från tidigare versioner.
    return dict(period=list(period), month=month, rows=rows, checks=checks,
                **({"transfers": transfers} if transfers else {}),
                status=value(conn, f"month-status-{month['id']}") if month else None,
                copy=value(conn, planning.undo_key(period)))


def links(conn, states):
    """Stoppa återkoppling till ett borttaget, utbytt eller ändrat konto, lån eller schema."""
    refs = set()
    for state in states:
        for move in state.get("transfers", []):
            refs.update(("accounts", move[k]) for k in ("source", "target"))
        for row in state["rows"] + state["checks"] + [state.get("month") or {}]:
            for field, table in (("account_id", "accounts"), ("debt_id", "debts"),
                                 ("subscription_id", "subscriptions"), ("fx_rate_id", "fx_rates"),
                                 ("import_batch", "import_batches")):
                if row.get(field):
                    refs.add((table, row[field]))
    linked = []
    for table, ident in sorted(refs):
        fields = "id,file_sha256,created,undone" if table == "import_batches" else "*"
        row = conn.execute(f"SELECT {fields} FROM {table} WHERE id=?", (ident,)).fetchone()
        data = dict(row) if row else None
        # Ett tomt nytt fält får inte göra ångersteg från före uppgraderingen ogiltiga.
        if table == "subscriptions" and data and data.get("anchor_day") is None:
            data.pop("anchor_day", None)
        if table == "subscriptions" and data and data.get("payment_group") is None:
            data.pop("payment_group", None)
        linked.append([table, ident, data])
    return planning.digest(linked)


def prices(conn, sid):
    if sid:
        return db.rows(conn.execute("SELECT * FROM sub_prices WHERE sub_id=? ORDER BY valid_from", (sid,)))
    return []


def price_revision(conn, sid, start, stop, original_ids=None):
    if not sid:
        return None
    # Även en ny synkad rad kan använda det ändrade schemapriset.
    rows = db.rows(conn.execute(
        "SELECT i.id,m.year,m.month FROM items i JOIN months m ON m.id=i.month_id "
        "WHERE i.subscription_id=? AND i.due_date>=? AND (? IS NULL OR i.due_date<?) ORDER BY i.id",
        (sid, start, stop, stop)))
    if original_ids:
        for row in rows:
            row["id"] = original_ids.get(row["id"], row["id"])
        rows.sort(key=lambda r: r["id"])
    return planning.digest([prices(conn, sid), rows])


def debit_dates(states, after):
    dates = set()
    for state, current in zip(states, after):
        year, month = state["period"]
        start = f"{year}-{month:02d}-01"
        affected = {r["id"] for r in state["rows"]} | set(state["added"])
        for row in state["rows"] + current["rows"]:
            if row["id"] in affected and calc.direct_debit(row) and row["budget"] and not row["paid"] and row["actual"] is None:
                dates.add(max(start, row["due_date"] or start))
    return sorted(dates)


def review_token(entry):
    # En öppen dialog som passerar ett dragningsdatum måste granskas på nytt.
    today = calc.iso_today()
    passed = [d for d in entry["debits"] if entry["today"] < d <= today]
    return planning.digest([entry["token"], passed]), passed


def stack(conn, period):
    return json.loads(value(conn, key(period)) or "[]")


def changes(before, after):
    """Spara tidigare innehåll bara för berörda rader."""
    now = {i["id"]: i for i in after["rows"]}
    old = {i["id"]: i for i in before["rows"]}
    return {**before, "rows": [i for iid, i in old.items() if now.get(iid) != i],
            "added": sorted(now.keys() - old.keys()), "deleted": sorted(old.keys() - now.keys()),
            "after": planning.digest(after)}


def matches(entry, state, current):
    """Vanlig ångring rör aldrig överföringar. Kontrollera övriga fält exakt som tidigare."""
    if entry["action"] not in CLEAR and state["month"] is not None:
        current = dict(current)
        current.pop("transfers", None)
        if state.get("transfers"):
            current["transfers"] = state["transfers"]
    return state["after"] == planning.digest(current)


def record(conn, before, action, *, label="", sid=None, old_prices=None, inline=None, start=None, stop=None):
    period = before[0]["period"]
    after = [snapshot(conn, state["period"]) for state in before]
    if before == after and (old_prices or []) == prices(conn, sid):
        return
    entries = stack(conn, period)
    if entries and not matches(entries[-1], entries[-1]["states"][0], before[0]):
        entries = []
    states = [changes(a, b) for a, b in zip(before, after)]
    if inline and entries:
        # Direktredigeringen sparades redan. Hämta originalet från servern.
        previous = entries[-1]
        first = previous["states"][0]
        if (previous["action"] == "edit" and len(first["rows"]) == 1
                and (first["rows"][0]["id"], first["rows"][0]["budget"]) == inline):
            states[0] = dict(first, after=states[0]["after"])
            entries.pop()
    budget = None
    if len(states[0]["rows"]) == 1 and action in ("edit", "forward"):
        old = states[0]["rows"][0]
        new = next(i for i in after[0]["rows"] if i["id"] == old["id"])
        if old["budget"] != new["budget"]:
            budget = [new["budget"], old["budget"]]
    if action not in CLEAR and action not in ("delete", "schedule"):
        for state in states:
            state.pop("copy", None)
    entry = dict(budget=budget, token=secrets.token_hex(16), action=action, label=label, states=states,
                 links=links(conn, states), sid=sid, prices=old_prices or [],
                 debits=debit_dates(states, after), today=calc.iso_today(),
                 start=start, stop=stop, price_revision=price_revision(conn, sid, start, stop))
    entries.append(entry)
    put(conn, key(period), json.dumps(entries[-LIMIT:], ensure_ascii=False))


def summary(conn, period):
    entries = stack(conn, period)
    if not entries:
        return None
    item = entries[-1]
    first = item["states"][0]
    if not matches(item, first, snapshot(conn, period)):
        return None
    token, passed = review_token(item)
    return dict(budget=item["budget"], token=token, passed=passed, action=item["action"], title=LABELS[item["action"]],
                label=item["label"], periods=[s["period"] for s in item["states"] if item["action"] == "month" or s["rows"] or s["added"]],
                price=bool(item["sid"]), password=item["action"] in CLEAR)


def checked(conn, period, token):
    entries = stack(conn, period)
    if not entries or not token or review_token(entries[-1])[0] != token:
        raise ValueError("Underlaget eller ett dragningsdatum har ändrats. Ladda om månaden och granska igen.")
    entry = entries[-1]
    for state in entry["states"]:
        y, m = state["period"]
        if not matches(entry, state, snapshot(conn, (y, m))):
            raise ValueError(f"Budgeten för {y}-{m:02d} har ändrats. Inget har ångrats.")
    if (links(conn, entry["states"]) != entry["links"] or
            price_revision(conn, entry["sid"], entry["start"], entry["stop"]) != entry["price_revision"]):
        raise ValueError("En kopplad uppgift eller ett pris har ändrats. Inget har ångrats.")
    return entries


def write_row(conn, table, row, update=False, reserved=0):
    # Kolumnnamn kommer från det lokala schemat, aldrig från en återläst kopia.
    cols = [c[1] for c in conn.execute(f"PRAGMA table_info({table})") if c[1] in row and c[1] != "id"]
    args = [row[c] for c in cols]
    iid = row["id"]
    if update:
        conn.execute(f"UPDATE {table} SET " + ",".join(c+"=?" for c in cols) + " WHERE id=?", args+[iid])
        return iid
    # SQLite kan ha återanvänt det gamla numret i en helt annan månad.
    if conn.execute(f"SELECT 1 FROM {table} WHERE id=?", (iid,)).fetchone():
        # Håll även nummer i äldre ångersteg lediga vid flera borttagningar i rad.
        largest = conn.execute(f"SELECT MAX(id) FROM {table}").fetchone()[0]
        iid = max(largest, reserved) + 1
    return conn.execute(f"INSERT INTO {table}(id,{','.join(cols)}) VALUES(?," +
                        ",".join("?" for _ in cols)+")", [iid]+args).lastrowid


def moved_copy(copy, mid, ids):
    if not copy:
        return copy
    data = json.loads(copy)
    if data.get("month"):
        data["month"]["id"] = mid
    for row in data["rows"]:
        row.update(month_id=mid, id=ids.get(row["id"], row["id"]))
    for ref in data.get("resume", []):
        # Bara köpet ligger i den återställda månaden. Källradens id hör till en annan månad.
        ref["charge"] = ids.get(ref["charge"], ref["charge"])
    return json.dumps(data)


def moved_snapshot(original, mid, ids):
    """Översätt bara identiteter, inte underlag eller kopplade uppgifter."""
    if not original["month"]:
        return original
    rows = [dict(r, month_id=mid, id=ids.get(r["id"], r["id"])) for r in original["rows"]]
    return dict(original, month=dict(original["month"], id=mid),
                rows=sorted(rows, key=lambda r: (r["sort"], r["id"])),
                copy=moved_copy(original["copy"], mid, ids))


def rebase(conn, owner, entries, restored, mid, ids):
    """Spela de korta ändringslistorna bakåt i minnet efter en nummerkonflikt.

    Kräv att varje ursprunglig kontrollsumma fortfarande stämmer. Andra
    månaders versioner och kontroller för kopplade uppgifter lämnas orörda.
    """
    inverse = {new: old for old, new in ids.items()}
    original = moved_snapshot(snapshot(conn, restored["period"]), restored["month"]["id"], inverse)
    original["copy"] = restored["copy"]
    # Samma månad kan ingå i ångersteg med olika startmånader. Följ bara
    # kedjor som matchar exakt, även när en annan månads ångersteg ligger emellan.
    stacks = {owner: entries}
    for name, raw in conn.execute("SELECT key,value FROM meta WHERE key LIKE 'history-%' AND key<>?", (owner,)):
        stacks[name] = json.loads(raw)
    by_snapshot = {}
    for name, stack_entries in stacks.items():
        for entry in stack_entries:
            for index, state in enumerate(entry["states"]):
                if state["period"] == restored["period"]:
                    by_snapshot.setdefault(state["after"], []).append((name, entry, index))
    changed = set()
    pending = [original]
    while pending:
        original = pending.pop()
        if not original["month"]:
            continue
        for name, entry, index in by_snapshot.pop(planning.digest(original), []):
            state = entry["states"][index]
            changed.add(name)
            rows = {r["id"]: r for r in original["rows"] if r["id"] not in state["added"]}
            rows.update((r["id"], r) for r in state["rows"])
            before = dict(period=state["period"], month=state["month"], checks=state["checks"],
                          rows=sorted(rows.values(), key=lambda r: (r["sort"], r["id"])),
                          status=state["status"], copy=state.get("copy", original["copy"]))
            if state.get("transfers"):
                before["transfers"] = state["transfers"]
            new_state = changes(moved_snapshot(before, mid, ids), moved_snapshot(original, mid, ids))
            if "copy" not in state:
                new_state.pop("copy")
            entry["states"][index] = new_state
            if entry["sid"]:
                args = (conn, entry["sid"], entry["start"], entry["stop"])
                if entry["price_revision"] == price_revision(*args, original_ids=inverse):
                    entry["price_revision"] = price_revision(*args)
            pending.append(before)
    for name in changed - {owner}:
        put(conn, name, json.dumps(stacks[name], ensure_ascii=False))


def restore(conn, state, action, entries, owner):
    period = state["period"]
    month = state["month"]
    if month is None:
        conn.execute("DELETE FROM months WHERE year=? AND month=?", period)
        return
    mid = month["id"]
    if action in ("remove", "month"):
        mid = write_row(conn, "months", month, update=action == "month")
    conn.executemany("DELETE FROM items WHERE id=? AND month_id=?", [(i, mid) for i in state["added"]])
    ids = {}
    reserved = max((r["id"] for e in entries for r in e["states"][0]["rows"]), default=0)
    reserved = max([reserved, *(r["id"] for r in state["rows"])])
    for row in state["rows"]:
        update = action not in ("remove", "delete") and row["id"] not in state.get("deleted", ())
        ids[row["id"]] = write_row(conn, "items", {"payment_group": None, **row, "month_id": mid}, update, reserved)
    if action == "remove":
        conn.executemany("INSERT INTO account_transfers(id,year,month,source,target,amount) "
                         "VALUES(:id,:year,:month,:source,:target,:amount)", state.get("transfers", []))
        conn.executemany("INSERT INTO reserve_checks(account_id,year,month,balance) "
                         "VALUES(:account_id,:year,:month,:balance)", state["checks"])
    moved = mid != month["id"] or any(a != b for a, b in ids.items())
    if action in CLEAR or action in ("delete", "schedule"):
        copy = state["copy"]
        if moved:
            copy = moved_copy(copy, mid, ids)
        put(conn, planning.undo_key(period), copy)
    # Radutlösarna nollställer status vid ändring. Lägg tillbaka den sist.
    put(conn, f"month-status-{mid}", state["status"])
    if action in ("remove", "delete", "schedule") and moved:
        rebase(conn, owner, entries, state, mid, ids)


def undo(conn, period, entries):
    entry = entries.pop()
    if entry["sid"]:
        old = {p["valid_from"]: p for p in entry["prices"]}
        for row in prices(conn, entry["sid"]):
            prev = old.get(row["valid_from"])
            if not prev:
                conn.execute("DELETE FROM sub_prices WHERE id=?", (row["id"],))
            elif prev != row:
                write_row(conn, "sub_prices", prev, update=True)
    for state in entry["states"]:
        restore(conn, state, entry["action"], entries, key(period))
    put(conn, key(period), json.dumps(entries, ensure_ascii=False) if entries else None)
    db.audit(conn, "month_undo", (period, entry["action"]))
