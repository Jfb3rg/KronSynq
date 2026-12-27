"""Granska en budgetändring mot samma återkommande rad i senare månader."""
from collections import defaultdict

from . import calc, db, planning, subs


def supported(row):
    if calc.idle_subscription(row) or row["kind"] == "reserve_payment" or not (row["recurring"] or row["subscription_id"]):
        return False
    if row["kind"] == "debt_payment" and (row["amort"] is not None or row["interest"] is not None):
        return False
    return True


def schedule_price(conn, source, before):
    """Ett daterat pris i SEK lämnar äldre priser och nästa planerade prisändring intakta."""
    sid = source["subscription_id"]
    schedule = dict(conn.execute("SELECT * FROM subscriptions WHERE id=?", (sid,)).fetchone())
    dates = subs.charge_dates(schedule, *subs.month_bounds(source["year"], source["month"]))
    if not dates or schedule["cycle"] not in subs.CYCLE_MONTHS:
        raise ValueError("Kontrollera abonnemangets betalningsperiod under Abonnemang.")
    prices = db.rows(conn.execute("SELECT * FROM sub_prices WHERE sub_id=? ORDER BY valid_from", (sid,)))
    current = subs.price_at(prices, dates[0])
    if not current or current["currency"] != "SEK" or current["amount"] != before:
        raise ValueError("Priset avviker från betalningsschemat. Ändra priset under Abonnemang.")
    start = dates[0].isoformat()
    stop = next((p["valid_from"] for p in prices if p["valid_from"] > start), None)
    return dict(start=start, stop=stop, schedule=schedule, prices=prices)


def preview(conn, source, before, amount, fx):
    if not supported(source) or before == amount or source["budget"] not in (before, amount):
        raise ValueError("Välj ett nytt budgetbelopp för en återkommande post.")
    sid = source["subscription_id"]
    key = source["series_key"] or f"rad-{source['id']}"
    if source["kind"] == "card_sub" and not sid and before == 0:
        raise ValueError("Starta abonnemanget för den valda månaden först.")
    if sid and amount < 0:
        raise ValueError("Priset kan inte vara negativt.")
    pricing = schedule_price(conn, source, before) if sid else None
    match = "i.subscription_id=?" if sid else "i.series_key=? AND i.subscription_id IS NULL"
    start = source["year"], source["month"]
    rows = db.rows(conn.execute(
        "SELECT i.*,m.year,m.month,s.value AS status FROM items i JOIN months m ON m.id=i.month_id "
        "LEFT JOIN meta s ON s.key='month-status-'||m.id "
        f"WHERE {match} AND (m.year,m.month)>=(?,?) ORDER BY m.year,m.month,i.id",
        (sid or key, *start)))
    periods = defaultdict(list)
    for row in rows:
        periods[row["year"], row["month"]].append(row)
    if len(periods.get(start, [])) > 1:
        raise ValueError("Flera rader delar samma koppling i den här månaden. Ändra dem var för sig.")
    checked = set(map(tuple, conn.execute("SELECT year,month FROM reserve_checks")))
    statuses = []
    ids = []
    archived = {y: planning.archived_links(conn, y) for y in {p[0] for p in periods}}
    today = calc.iso_today()
    for period, group in periods.items():
        if period == start:
            continue
        row = group[0]
        reason = None
        if len(group) > 1:
            reason = "Flera träffar"
        elif not supported(row) or planning.signature(row) != planning.signature(source):
            reason = "Ändrad rad"
        elif row["account_id"] in archived[period[0]][0] or row["debt_id"] in archived[period[0]][1]:
            reason = "Arkiverat konto eller lån"
        elif row["status"] == "done":
            reason = "Klar månad"
        elif period in checked:
            reason = "Avstämd månad"
        elif row["actual"] is not None or calc.booked(row, row, today):
            reason = "Betald eller har utfall"
        elif row["budget"] != before or row["budget_fx"] != source["budget_fx"]:
            reason = "Eget belopp eller egen kurs"
        elif pricing:
            dates = subs.charge_dates(pricing["schedule"], *subs.month_bounds(*period))
            if not dates or (pricing["stop"] and dates[0].isoformat() >= pricing["stop"]):
                reason = "Annan prisperiod"
        if not reason:
            ids.append(row["id"])
        statuses.append(dict(period=period, reason=reason))
    revision = planning.digest([source, rows, before, amount, fx, pricing, statuses])
    return dict(months=statuses, revision=revision, changed=len(ids),
                price_from=pricing and pricing["start"], price_until=pricing and pricing["stop"]), ids


def apply(conn, source, plan, ids, amount, fx):
    sid = source["subscription_id"]
    if sid:
        conn.execute("INSERT INTO sub_prices(sub_id,valid_from,amount,currency) VALUES(?,?,?,'SEK') "
                     "ON CONFLICT(sub_id,valid_from) DO UPDATE SET amount=excluded.amount",
                     (sid, plan["price_from"], amount))
    conn.executemany("UPDATE items SET budget=?,budget_fx=?,"
                     "orig_amount=CASE WHEN orig_currency='SEK' THEN ? ELSE orig_amount END WHERE id=?",
                     [(amount, fx, amount, iid) for iid in ids])
    db.audit(conn, "budget_forward", (source["id"], len(ids)))


MONTH_FIELDS = {"gross": "Bruttolön", "living_budget": "Levnadsbudget"}


def month_preview(conn, start, field, before, amount):
    """Följ bara samma belopp i redan skapade månader. En nolla är också ett belopp."""
    if field not in MONTH_FIELDS or amount == before:
        raise ValueError("Ange ett nytt belopp för bruttolön eller levnadsbudget.")
    rows = db.rows(conn.execute(
        "SELECT m.*,s.value AS status FROM months m LEFT JOIN meta s ON s.key='month-status-'||m.id "
        "WHERE (year,month)>=(?,?) ORDER BY year,month", start))
    if not rows or (rows[0]["year"], rows[0]["month"]) != start or rows[0][field] != before:
        raise ValueError("Startmånaden har ändrats. Ladda om månaden.")
    checks = set(map(tuple, conn.execute(
        "SELECT year,month FROM reserve_checks UNION SELECT year,month FROM debt_balances")))
    months = []
    for row in rows:
        period = row["year"], row["month"]
        reason = None
        if row["status"] == "done":
            reason = "Klar månad"
        elif period in checks:
            reason = "Avstämd månad"
        elif row[field] != before:
            reason = "Eget belopp"
        months.append(dict(period=period, amount=row[field], reason=reason))
    if months[0]["reason"]:
        raise ValueError("Välj en startmånad som varken är klar eller avstämd.")
    return dict(months=months, revision=planning.digest([field, amount, rows, months]))


def apply_month(conn, plan, field, amount):
    from . import history

    if field not in MONTH_FIELDS:
        raise ValueError("Okänd månadsuppgift.")
    states = [history.snapshot(conn, row["period"]) for row in plan["months"] if not row["reason"]]
    conn.executemany(f"UPDATE months SET {field}=? WHERE id=?",
                     [(amount, state["month"]["id"]) for state in states])
    history.record(conn, states, "month", label=MONTH_FIELDS[field])
    db.audit(conn, "month_forward", (field, len(states)))
