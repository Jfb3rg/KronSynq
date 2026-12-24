"""Läsande kopieringsförslag och prognos. Endast apply och undo skriver."""

import hashlib
import json

from . import calc, db, money, subs


def charges(conn, dst, existing):
    start, end = subs.month_bounds(*dst)
    linked = {i["subscription_id"] for i in existing}
    for s in db.rows(conn.execute("SELECT * FROM subscriptions ORDER BY id")):
        if s["id"] in linked:
            continue
        prices = db.rows(
            conn.execute("SELECT * FROM sub_prices WHERE sub_id=?", (s["id"],))
        )
        for date in subs.charge_dates(s, start, end):
            p = subs.price_at(prices, date)
            if not p:
                continue
            rate, rid, _ = subs.rate_for(conn, p["currency"], date)
            sek = subs.convert(p["amount"], rate)
            note = s["note"] or ""
            if p["currency"] != "SEK":
                note += f" {money.fmt(p['amount'], False)} {p['currency']} × {rate / 1e6:.4f}"
            yield dict(
                kind=s["kind"] if s["kind"] in calc.BILL_KINDS else "card_sub",
                label=s["name"],
                category=s["category"] or "Abonnemang",
                budget=sek,
                due_date=date.isoformat(),
                method=s["method"],
                note=note,
                recurring=0,
                subscription_id=s["id"],
                orig_amount=p["amount"],
                orig_currency=p["currency"],
                fx_rate_id=rid,
                series_key=f"sub-{s['id']}",
                rate=rate,
                paid=0,
                actual=None,
            )


def signature(row):
    return (
        row["kind"],
        row["label"].strip().casefold(),
        row.get("account_id"),
        row.get("debt_id"),
    )


def contract_name(label):
    return " ".join(label.casefold().split())


def contract_match(row, rows):
    """Ett manuellt bokat avtal kan ligga som räkning, autogiro eller kortpost."""
    return any(
        i["kind"] in ("bill", "autogiro", "card_sub")
        and row["kind"] in ("bill", "autogiro", "card_sub")
        and contract_name(i["label"]) == contract_name(row["label"])
        for i in rows
    )


def eligible(i):
    """Uttag ur reserv kopieras aldrig. En kortfaktura kräver att den är återkommande."""
    return (
        not i["subscription_id"]
        and i["kind"] != "reserve_payment"
        and (i["kind"] != "card_invoice" or bool(i["recurring"]))
        and not (
            i["method"] == "kreditkort"
            and not i["recurring"]
            and i["kind"] == "bill"
            and (i["actual"] is not None or i["paid"])
        )
    )


def move_due_date(item, src, dst):
    """Behåll avståndet till budgetmånaden, till exempel en räkning för januari som förfaller 1 februari.

    Returnerar (datum, ursprunglig dag, förskjutning, bevarad). Ett datum mer än en månad bort
    läggs i målmånaden, så att ett gammalt eller felskrivet årtal inte följer med.
    """
    due = subs.parse_date(item["due_date"])
    day = item["anchor_day"] or due.day
    offset = (due.year - src[0]) * 12 + due.month - src[1]
    kept = abs(offset) <= 1
    date = subs.add_months(subs.month_bounds(*dst)[0], offset if kept else 0, day)
    return date, day, offset, kept


def copied_fx(item):
    """Valutaunderlaget följer bara med när det fortfarande motsvarar budgetbeloppet."""
    try:
        fx = json.loads(item["budget_fx"] or "null")
        if fx and subs.convert(fx["amount"], fx["rate_micro"]) == item["budget"]:
            return fx
    except (KeyError, TypeError, ValueError):
        pass
    return None


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def month_progress(conn, year, month, current, items):
    """Ett betalt belopp kan påbörja en månad. Bara användaren får markera den som klar."""
    states = ["new"] * 12
    periods = conn.execute(
        "SELECT m.month, p.value, m.gross!=0 OR m.living_budget!=0 OR trim(m.note)!='' OR "
        "EXISTS(SELECT 1 FROM items i WHERE i.month_id=m.id AND "
        "(i.budget!=0 OR i.actual IS NOT NULL OR i.paid=1)) AS started "
        "FROM months m LEFT JOIN meta p ON p.key='month-status-'||m.id WHERE m.year=?", (year,))
    for number, stored, started in periods:
        states[number - 1] = stored or ("started" if started else "new")
    return states, digest([current, items, states[month - 1]]) if current else None


def scheduled_names(conn, base, dst):
    """Avtal i kopieringsperioden styr även månader då inget ska dras."""
    if not base:
        return set()
    start = subs.month_bounds(base["year"], base["month"])[0].isoformat()
    end = subs.month_bounds(*dst)[1].isoformat()
    return {contract_name(r["name"]) for r in conn.execute(
        "SELECT name FROM subscriptions WHERE start_date<=? AND (end_date IS NULL OR end_date>=?)",
        (end, start))}


def follows_schedule(item, names):
    return (item["kind"] in ("card_sub", "autogiro", "bill") and item["recurring"]
            and contract_name(item["label"]) in names)


def archived_links(conn, year):
    return ({a["id"] for a in conn.execute("SELECT * FROM accounts WHERE archived=1")
             if calc.archived_in_year(conn, a, year)},
            {d["id"] for d in conn.execute("SELECT * FROM debts WHERE archived=1")
             if calc.archived_in_year(conn, d, year, debt=True)})


def preview(conn, src, dst, mode="full", selected=None, once=False, fill_empty=False):
    if mode not in ("full", "recurring", "select", "empty"):
        raise ValueError("Ogiltigt val")
    target, existing = calc.load_month(conn, *dst)
    if mode == "empty" and target:
        raise ValueError("Månaden finns redan")
    source, items = (None, []) if mode == "empty" else calc.load_month(conn, *src)
    if mode != "empty" and (not source or src == dst):
        raise ValueError("Välj en annan, befintlig källmånad")
    fields = {}
    if source and not target and mode != "select":
        fields = {k: source[k] for k in ("gross", "living_budget", "note")}
    rows, conflicts, notes, choices = [], [], [], []
    can_fill = bool(source and target and mode != "select" and not existing
                    and not target["gross"] and not target["living_budget"]
                    and (source["gross"] or source["living_budget"]))
    if fill_empty and not can_fill:
        raise ValueError("Månaden är inte längre tom. Granska den på nytt.")
    if fill_empty:
        fields = {"gross": source["gross"], "living_budget": source["living_budget"]}
        notes.append("Månadens anteckning behålls. Bruttolön och levnadsbudget hämtas från källan.")
    elif target:
        notes.append("Befintliga poster, bruttolön, levnadsbudget och månadsanteckning behålls.")
    contracts = [] if not source else list(charges(conn, dst, existing))
    # Direktinmatning och importerad C22 kan ha olika namn och serienycklar.
    transport = {a["id"] for a in calc.accounts_by_id(conn).values()
                 if a["kind"] == "reserve" and a["purpose"] == "transport"}
    filled = {i["account_id"] for i in existing if i["kind"] == "reserve_alloc"}
    legacy_zero = False
    if target and target["import_batch"] and mode != "select" and not fill_empty:
        batch = conn.execute("SELECT summary FROM import_batches WHERE id=?", (target["import_batch"],)).fetchone()
        legacy_zero = bool(batch and not json.loads(batch[0] or "{}").get("transport_zero_preserved"))
    # Redan synkade avtal saknas i charges(). Kontrollera även dem när en
    # manuell rad från ett äldre blad kopieras till en befintlig månad.
    booked = [i for i in existing if i["subscription_id"]]
    scheduled = scheduled_names(conn, source, dst)
    keys = {i["series_key"] for i in existing}
    names = {signature(i) for i in existing + contracts}
    archived_accounts, archived_debts = archived_links(conn, dst[0])
    for i in items:
        if i.get("account_id") in archived_accounts or i.get("debt_id") in archived_debts:
            notes.append(f"{i['label']} hoppas över eftersom kontot eller skulden är arkiverad.")
            continue
        if not eligible(i):
            if i["kind"] == "card_invoice" and not i["subscription_id"]:
                notes.append(f"{i['label']} är en kortfaktura som inte är markerad som återkommande och ingår inte.")
                continue
            notes.append(
                f"{i['label']} följer ett betalningsschema eller är en separat betalning eller ett köp."
            )
            continue
        choices.append(
            dict(
                id=i["id"],
                label=i["label"],
                budget=i["budget"],
                recurring=i["recurring"],
            )
        )
        if mode == "select":
            if i["id"] not in (selected or []):
                continue
        elif not i["recurring"] and not (once and mode == "full"):
            notes.append(f"{i['label']} är en engångspost och ingår inte.")
            continue
        if i["kind"] == "reserve_alloc" and i["account_id"] in transport:
            # Äldre Excel-import sparade ingen rad för noll. Välj poster kan fylla en lucka.
            if legacy_zero and i["account_id"] not in filled:
                notes.append("Den äldre importen kan ha haft 0 kr för Transport. Använd Välj poster om du vill kopiera beloppet.")
            if i["account_id"] in filled or legacy_zero:
                conflicts.append(i["label"])
                continue
        if i["kind"] == "savings_transfer" and any(
                other["kind"] == "savings_transfer"
                and contract_name(other["label"]) == contract_name(i["label"])
                and (not i["account_id"] or not other["account_id"]) for other in existing):
            conflicts.append(i["label"])
            continue
        row = {k: i[k] for k in calc.COPY_FIELDS}
        row["series_key"] = i["series_key"] or f"rad-{i['id']}"
        if (
            row["series_key"] in keys
            or signature(i) in names
            or contract_match(i, contracts)
            or contract_match(i, booked)
        ):
            conflicts.append(i["label"])
            continue
        if mode != "select" and follows_schedule(i, scheduled):
            notes.append(f"{i['label']} följer betalningsschemat och har ingen ny debitering denna månad.")
            continue
        if i["due_date"]:
            date, day, offset, kept = move_due_date(i, src, dst)
            row.update(due_date=date.isoformat(), anchor_day=day)
            if date.day != day:
                notes.append(
                    f"{i['label']} flyttas från dag {day} till {date.isoformat()}."
                )
            if not kept:
                notes.append(f"{i['label']} förföll {i['due_date']}, långt från källmånaden. "
                             f"Kontrollera det nya datumet {date.isoformat()}.")
            elif offset:
                when = "månaden efter" if offset > 0 else "månaden före"
                notes.append(f"{i['label']} förfaller {date.isoformat()}, {when} budgetmånaden som i källan.")
        fx = copied_fx(i)
        if fx:
            row["budget_fx"] = i["budget_fx"]
            notes.append(f"{i['label']} kopieras som {money.fmt(i['budget'])}. Underlaget "
                         f"{money.fmt(fx['amount'], False)} {fx['currency']} och kursen"
                         f"{' från ' + fx['date'] if fx.get('date') else ''} behålls. Ingen ny kurs hämtas.")
        rows.append(row)
    for row in contracts:
        if contract_match(row, existing) or signature(row) in {
            signature(i) for i in existing
        }:
            conflicts.append(row["label"])
        else:
            rows.append(row)
    data = dict(
        src=src,
        dst=dst,
        fields=fields,
        rows=rows,
        conflicts=conflicts,
        notes=notes,
        choices=choices,
        can_fill=can_fill,
        created=not target,
    )
    data["revision"] = digest([data, target, existing])
    return data


def insert(conn, mid, record):
    row = dict(record, month_id=mid)
    if "rate" in row:
        row["fx_rate_id"] = subs.lock_rate_used(
            conn,
            row["orig_currency"],
            subs.parse_date(row["due_date"]),
            row.pop("rate"),
            row["fx_rate_id"],
        )
    return conn.execute(
        f"INSERT INTO items({','.join(row)}) VALUES({','.join('?' for _ in row)})",
        list(row.values()),
    ).lastrowid


def undo_key(dst):
    return f"copy-{dst[0]}-{dst[1]}"


def apply(conn, plan):
    dst = plan["dst"]
    mid, created = db.get_or_create_month(conn, *dst)
    if created and plan["fields"]:
        conn.execute(
            "UPDATE months SET gross=:gross,living_budget=:living_budget,note=:note WHERE id=:id",
            dict(plan["fields"], id=mid),
        )
    filled = not created and bool(plan["fields"])
    if filled:
        conn.execute("UPDATE months SET gross=?, living_budget=? WHERE id=?",
                     (plan["fields"]["gross"], plan["fields"]["living_budget"], mid))
    ids = {insert(conn, mid, r) for r in plan["rows"]}
    if created or ids or filled:
        month, rows = calc.load_month(conn, *dst)
        state = dict(
            month=month if created else None, filled=plan["fields"] if filled else None,
            rows=[i for i in rows if i["id"] in ids]
        )
        conn.execute(
            "INSERT OR REPLACE INTO meta VALUES(?,?)",
            (undo_key(dst), json.dumps(state)),
        )
    return dict(month_id=mid, created=created, added=len(ids))


def undo(conn, dst):
    key = undo_key(dst)
    stored = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    if not stored:
        raise ValueError("Ingen kopiering att ångra")
    if conn.execute("SELECT 1 FROM reserve_checks WHERE year=? AND month=?", dst).fetchone():
        raise ValueError("Månaden har ett avstämt saldo. Ta bort avstämningen innan du ångrar kopieringen.")
    state = json.loads(stored[0])
    month, rows = calc.load_month(conn, *dst)
    for i in state["rows"]:
        if any(all(r.get(k)==i.get(k) for k in r) for r in rows):
            conn.execute("DELETE FROM items WHERE id=?", (i["id"],))
    if month and state.get("filled"):
        for field in ("gross", "living_budget"):
            if month[field] == state["filled"][field]:
                conn.execute(f"UPDATE months SET {field}=0 WHERE id=?", (month["id"],))
    if month and month == state["month"]:
        conn.execute(
            "DELETE FROM months WHERE id=? AND NOT EXISTS(SELECT 1 FROM items WHERE month_id=?)",
            (month["id"], month["id"]),
        )
    conn.execute("DELETE FROM meta WHERE key=?", (key,))


def forecast(conn, year):
    """Fyll bara luckor efter senaste budget. Lagda rader ersätter antaganden."""
    accounts = calc.accounts_by_id(conn)
    prev = conn.execute(
        "SELECT year,month FROM months WHERE year<? ORDER BY year DESC,month DESC LIMIT 1",
        (year,),
    ).fetchone()
    base, template = calc.load_month(conn, *prev) if prev else (None, [])
    archived_accounts, archived_debts = archived_links(conn, year)
    result = []
    for m in range(1, 13):
        month, items = calc.load_month(conn, year, m)
        if month:
            base, template = month, items
        else:
            scheduled = scheduled_names(conn, base, (year, m))
            items = [
                dict(i, actual=None, paid=0)
                for i in template
                if eligible(i) and i["recurring"] and not follows_schedule(i, scheduled)
                and i.get("account_id") not in archived_accounts and i.get("debt_id") not in archived_debts
            ]
            # Befintlig månad är användarens plan, även om avtal saknas där.
            contracts = list(charges(conn, (year, m), items))
            items = [i for i in items if not contract_match(i, contracts)] + contracts
        sm = calc.summarize(base, items, accounts, projection=not month)
        result.append(
            dict(
                month=m,
                planned=bool(month),
                income=sm["income_total"],
                bills=sm["bills_total"],
                savings=sm["savings_budget"],
                extra=sm["extra"],
                cash=sm["cashflow"]["net"],
                actual=sm["real"]["net"],
                remaining=sm["cashflow"]["net"] - sm["real"]["net"],
            )
        )
    return result
