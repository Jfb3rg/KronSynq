"""Jämför ett års befintliga månadsbudgetar med abonnemangens betalningsscheman."""
from collections import defaultdict

from . import calc, db, history, money, planning, subs


def overview(row, conn=None):
    if not row:
        return None
    fields = {k: row[k] for k in ("label", "due_date", "budget", "method", "kind")}
    if row["orig_currency"] not in (None, "SEK") and row["orig_amount"] is not None:
        fields.update(orig_currency=row["orig_currency"], orig_amount=row["orig_amount"])
        if conn is not None:
            rate = conn.execute("SELECT source, date, rate_micro FROM fx_rates WHERE id=?",
                                (row["fx_rate_id"],)).fetchone()
            if rate:
                fields.update(rate_source=rate["source"], rate_date=rate["date"], rate_micro=rate["rate_micro"])
            elif row.get("rate"):
                fields.update(rate_source="reserv", rate_date=None, rate_micro=row["rate"])
    return fields


def proposed_row(conn, schedule, date, prices, old):
    price = subs.price_at(prices, date)
    if not price:
        raise ValueError("Pris saknas")
    if (old and price["currency"] != "SEK"
            and (price["currency"], price["amount"]) == (old["orig_currency"], old["orig_amount"])):
        # En ny växelkurs är aldrig i sig en prisändring. Behåll även det låsta kronbeloppet.
        return dict(old, due_date=date.isoformat(), method=schedule["method"], kind=schedule["kind"],
                    label=schedule["name"], subscription_id=schedule["id"], series_key=f"sub-{schedule['id']}")
    new = planning.charge_row(conn, schedule, price, date)
    if old:
        # Behåll egna anteckningar. Byt endast ett automatiskt tillagt kursunderlag.
        note = old["note"]
        if old["fx_rate_id"] and old["orig_amount"] is not None:
            rate = conn.execute("SELECT rate_micro FROM fx_rates WHERE id=?", (old["fx_rate_id"],)).fetchone()
            if rate:
                note = note.removesuffix(f" {money.fmt(old['orig_amount'], False)} {old['orig_currency']} × {rate[0]/1e6:.4f}")
        new["note"] = note + new["note"][len(schedule["note"] or ""):]
        new["budget_fx"] = None
        new["category"] = old["category"]
        new["payment_group"] = old["payment_group"]
    return new


def preview(conn, year, month):
    """En rad per namn och månad. Tvetydiga kopplingar måste redas ut manuellt."""
    today = calc.iso_today()
    start = max(today, f"{year:04d}-{month:02d}-01")
    # Även en start som flyttats till nästa år kan ha kvar gamla rader här.
    # charge_dates nedan begränsar de nya beloppen till respektive månad.
    schedules = {s["id"]: s for s in db.rows(conn.execute("SELECT * FROM subscriptions ORDER BY id"))}
    prices = defaultdict(list)
    for price in db.rows(conn.execute("SELECT * FROM sub_prices ORDER BY sub_id,valid_from")):
        prices[price["sub_id"]].append(price)
    changes, skipped, undo = [], [], []
    locked = planning.month_locks(conn)
    for num in range(month, 13):
        period = year, num
        if history.value(conn, history.key(period)):
            last = history.summary(conn, period)
            if last and last["action"] == "schedule":
                undo.append(dict(month=num, change=last))
        first, end = subs.month_bounds(*period)
        if end.isoformat() < start:
            continue
        mo, rows = calc.load_month(conn, *period)
        if not mo or period in locked:
            continue
        expected, linked = defaultdict(list), defaultdict(list)
        manual = defaultdict(list)
        for s in schedules.values():
            for date in subs.charge_dates(s, first, end):
                expected[planning.contract_name(s["name"])].append((s, date))
        for row in rows:
            sid = row["subscription_id"]
            if sid in schedules:
                linked[planning.contract_name(schedules[sid]["name"])].append(row)
            elif row["kind"] in ("card_sub", "autogiro", "bill"):
                manual[planning.contract_name(row["label"])].append(row)
        pairs = []
        for name in sorted(set(expected) | set(linked)):
            current, due = linked[name], expected[name]
            if len(current) > 1 or len(due) > 1:
                # Återstart inom månaden. Para enbart entydiga scheman i skilda perioder.
                by_id = {r["subscription_id"]: r for r in current}
                periods = sorted(subs.active_period(s) for s, _ in due)
                if (manual[name] or len(by_id) != len(current)
                        or not by_id.keys() <= {s["id"] for s, _ in due}
                        or any(a[1] >= b[0] for a, b in zip(periods, periods[1:]))):
                    skipped.append(dict(month=num, name=name, reason="Flera rader med samma namn"))
                    continue
                pairs.extend((by_id.get(s["id"]), [(s, date)]) for s, date in due)
                continue
            old = current[0] if current else None
            if due and not old and manual[name]:
                if len(manual[name]) != 1 or not calc.idle_subscription(manual[name][0]):
                    continue
                old = manual[name][0]
            pairs.append((old, due))
        for old, due in pairs:
            idle = old and calc.idle_subscription(old)
            if old and not idle and (old["actual"] is not None or calc.booked(old, mo, today)
                        or (old["due_date"] or first.isoformat()) < start
                        or old["kind"] not in ("card_sub", "autogiro", "bill")
                        or old["account_id"] or old["debt_id"]):
                continue
            new = None
            if due:
                s, date = due[0]
                if date.isoformat() < start:
                    continue
                try:
                    new = proposed_row(conn, s, date, prices[s["id"]], old)
                except ValueError as exc:
                    skipped.append(dict(month=num, name=s["name"], reason=str(exc)))
                    continue
                if idle:
                    new.update(recurring=0, anchor_day=None, budget_fx=None)
                if old and old["subscription_id"] == s["id"] and overview(old) == overview(new):
                    continue
            changes.append(dict(month=num, mid=mo["id"], old=old, new=new))
    shown = [dict(key=i, month=c["month"], before=overview(c["old"], conn), after=overview(c["new"], conn),
                  inactive=bool(c["old"] and calc.idle_subscription(c["old"])),
                  restart=bool(c["old"] and c["new"] and c["old"]["subscription_id"] != c["new"]["subscription_id"]))
             for i, c in enumerate(changes)]
    revision = planning.digest([year, month, today, changes, shown])
    return dict(year=year, month=month, start=start, changes=shown, skipped=skipped, undo=undo, revision=revision), changes


def apply(conn, year, month, revision, selected):
    plan, changes = preview(conn, year, month)
    if revision != plan["revision"]:
        raise ValueError("Underlaget har ändrats. Ladda om och granska månadsraderna igen.")
    if (not isinstance(selected, list) or not selected
            or any(type(i) is not int or not 0 <= i < len(changes) for i in selected)
            or len(set(selected)) != len(selected)):
        raise ValueError("Välj minst en giltig ändring. Varje rad kan bara väljas en gång.")
    chosen = [changes[i] for i in sorted(selected)]
    periods = sorted({(year, c["month"]) for c in chosen})
    before = [history.snapshot(conn, p) for p in periods]
    # Lägg till först så att SQLite inte återanvänder ett borttaget nummer i samma steg.
    for c in sorted(chosen, key=lambda x: x["new"] is None):
        old, new = c["old"], c["new"]
        if not old:
            planning.insert(conn, c["mid"], new)
        elif not new:
            conn.execute("DELETE FROM items WHERE id=?", (old["id"],))
        else:
            fields = planning.lock_charge(conn, new)
            fields = {k: v for k, v in fields.items() if old[k] != v}
            if fields:
                conn.execute("UPDATE items SET " + ",".join(k + "=?" for k in fields) + " WHERE id=?",
                             [*fields.values(), old["id"]])
    label = "1 månadsrad" if len(chosen) == 1 else f"{len(chosen)} månadsrader"
    history.record(conn, before, "schedule", label=label)
    db.audit(conn, "schedule_review", (periods, len(chosen)))
    return dict(count=len(chosen), first=periods[0])
