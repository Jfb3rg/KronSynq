"""Läsande kopieringsförslag och prognos. Endast apply och undo skriver."""

import hashlib
import json

from . import calc, db, money, subs

MONTH_NAMES = ("januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti",
               "september", "oktober", "november", "december")


def period_name(period):
    return f"{MONTH_NAMES[period[1] - 1]} {period[0]}"


def charges(conn, dst, existing, *, only_id=None, warnings=None):
    start, end = subs.month_bounds(*dst)
    linked = {i["subscription_id"] for i in existing}
    # Äldre databaser kan innehålla överlappande scheman. Behåll bokade
    # rader i första hand. En verklig återstart efter avslut får debitera igen.
    schedules = db.rows(conn.execute("SELECT * FROM subscriptions ORDER BY id"))
    seen = {}
    for s in sorted(schedules, key=lambda row: row["id"] not in linked):
        if only_id is not None and s["id"] != only_id:
            continue
        dates = subs.charge_dates(s, start, end)
        if not dates:
            continue
        periods = seen.setdefault(contract_name(s["name"]), [])
        first, last = subs.active_period(s)
        if any(a <= last and first <= b for a, b in periods):
            if warnings is not None:
                warnings.append(f'{s["name"]} har överlappande betalningsscheman. '
                                'Kontrollera schemana under Abonnemang. Ingen extra rad läggs till.')
            continue
        if s["id"] in linked:
            periods.append((first, last))
            continue
        prices = db.rows(
            conn.execute("SELECT * FROM sub_prices WHERE sub_id=?", (s["id"],))
        )
        for date in dates:
            p = subs.price_at(prices, date)
            if not p:
                if warnings is not None:
                    warnings.append(f'{s["name"]} saknar pris för {date.isoformat()}. Betalningen ingår inte.')
                continue
            periods.append((first, last))
            yield charge_row(conn, s, p, date)


def charge_row(conn, s, p, date):
    rate, rid, _ = subs.rate_for(conn, p["currency"], date)
    sek = subs.convert(p["amount"], rate)
    note = s["note"] or ""
    if p["currency"] != "SEK":
        note += f" {money.fmt(p['amount'], False)} {p['currency']} × {rate / 1e6:.4f}"
    return dict(
        kind=s["kind"] if s["kind"] in calc.BILL_KINDS else "card_sub",
        label=s["name"],
        category=s["category"] or "Abonnemang",
        budget=sek,
        due_date=date.isoformat(),
        method=s["method"],
        payment_group=s.get("payment_group"),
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


def charge_conflict(conn, row, existing, warnings):
    """En tidigare period kan ha en egen debitering under samma månad."""
    for other in existing:
        if not contract_match(row, [other]) and signature(row) != signature(other):
            continue
        sid = other.get("subscription_id")
        if sid and sid != row["subscription_id"]:
            periods = [subs.active_period(dict(r)) for r in conn.execute(
                "SELECT * FROM subscriptions WHERE id IN (?,?)", (sid, row["subscription_id"]))]
            if len(periods) == 2 and max(start for start, _ in periods) > min(end for _, end in periods):
                continue
        if calc.idle_subscription(other) and warnings is not None:
            warnings.append(f'{row["label"]} har en inaktiv rad på 0 kr. Behåll nollan eller välj '
                            'Abonnemang → Granska månadsrader för att använda schemat för kommande betalningar.')
        return True
    return False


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
    first, last = subs.month_bounds(base["year"], base["month"])
    target, end = subs.month_bounds(*dst)
    # Ett enstaka köp mellan månaderna får inte avsluta en fristående serie.
    # I själva köp- eller källmånaden gäller fortfarande skyddet mot dubbelräkning.
    schedules = conn.execute(
        "SELECT name, cycle, start_date, end_date FROM subscriptions WHERE start_date<=? "
        "AND (end_date IS NULL OR end_date>=?)", (end.isoformat(), first.isoformat()))
    names = set()
    for row in schedules:
        start, stop = subs.active_period(dict(row))
        if stop < first.isoformat():
            continue
        if row["cycle"] in ("once", "lifetime") and last.isoformat() < start < target.isoformat():
            continue
        names.add(contract_name(row["name"]))
    return names


def follows_schedule(item, names):
    return (item["kind"] in ("card_sub", "autogiro", "bill") and item["recurring"]
            and contract_name(item["label"]) in names)


def recurring_revision(row):
    # En ändrad anteckning eller sortering avslutar inte ett abonnemang.
    return digest({k: row[k] for k in ("kind", "label", "budget", "method", "recurring", "series_key",
                                       "due_date", "anchor_day", "budget_fx", "subscription_id")})


def saved_resume(conn, period, items):
    saved = conn.execute("SELECT value FROM meta WHERE key=?", (undo_key(period),)).fetchone()
    if not saved:
        return []
    charges = {(i["subscription_id"], i["id"]) for i in items if i["subscription_id"]}
    return [ref for ref in json.loads(saved[0]).get("resume", []) if (ref["schedule"], ref["charge"]) in charges]


def forget_copy(conn, period, *, keep_rows):
    """Nollställda betalningar ska inte bryta en serie som tillhör budgeten."""
    refs = saved_resume(conn, period, calc.load_month(conn, *period)[1]) if keep_rows else []
    if refs:
        conn.execute("UPDATE meta SET value=? WHERE key=?",
                     (json.dumps(dict(resume=refs, rows=[], reset=True)), undo_key(period)))
    else:
        conn.execute("DELETE FROM meta WHERE key=?", (undo_key(period),))


def resumed_rows(conn, period, items):
    """Återuppta bara en rad som kopieringen själv hoppade över för ett enstaka köp."""
    linked = {i["subscription_id"]: i for i in items if i["subscription_id"]}
    if not linked:
        return []
    refs = saved_resume(conn, period, items)
    if not refs:
        return []
    single = {r[0] for r in conn.execute("SELECT id FROM subscriptions WHERE cycle IN ('once','lifetime')")}
    result = []
    for ref in refs:
        charge = linked.get(ref["schedule"])
        if ref["schedule"] not in single:
            continue
        origin = tuple(ref["origin"])
        row = next((i for i in calc.load_month(conn, *origin)[1] if i["id"] == ref["id"]), None)
        if not row or recurring_revision(row) != ref["revision"]:
            continue
        if not contract_match(row, [charge]) or any(same_item(row, i) for i in items if i["subscription_id"] not in single):
            continue
        result.append(dict(row, origin=origin))
    return result


def archived_links(conn, year):
    return ({a["id"] for a in conn.execute("SELECT * FROM accounts WHERE archived=1")
             if calc.archived_in_year(conn, a, year)},
            {d["id"] for d in conn.execute("SELECT * FROM debts WHERE archived=1")
             if calc.archived_in_year(conn, d, year, debt=True)})


def without_archived(conn, rows, year):
    """Poster som arkiverats till året saknas med avsikt och gör inte månaden ofullständig."""
    accounts, debts = archived_links(conn, year)
    return [i for i in rows if i.get("account_id") not in accounts and i.get("debt_id") not in debts]


def same_item(a, b):
    """Samma budgetpost i två månader, även när den har bytt namn eller grupp."""
    return (bool(a["series_key"]) and a["series_key"] == b["series_key"]
            or signature(a) == signature(b) or contract_match(a, [b]))


def separate_allocs(item, source, target):
    """Avsättningar i målet till samma konto som inte motsvarar någon rad i källan.

    Kontot avgör, inte etiketten. Delbetalningar som finns i källan känns igen var för sig.
    """
    if item["kind"] != "reserve_alloc" or not item["account_id"]:
        return []
    def to_account(rows):
        return [r for r in rows if r["kind"] == "reserve_alloc" and r["account_id"] == item["account_id"]]
    parts = to_account(source)
    return [r for r in to_account(target) if not any(same_item(r, p) for p in parts)]


def loan_payment(conn, row, dst, planned=()):
    """Anpassa en föreslagen lånebetalning till skulden. Returnerar (rad eller None, besked, läge).

    Saldot följer planen, alltså även tidigare betalningar som ännu inte är avbockade.
    Utan känt saldo eller känd fördelning ändras inget belopp.
    """
    if row["kind"] != "debt_payment" or not row["budget"]:
        return row, None, None
    label = row["label"] or calc.KIND_LABEL["debt_payment"]
    if not row.get("debt_id"):
        return row, f"{label} saknar kopplat lån. Kontrollera beloppet och när betalningarna ska upphöra.", "unknown"
    balance = calc.debt_before_payment(conn, row["debt_id"], dst, planned)
    if balance is not None and balance <= 0:
        return None, f"{label} hoppas över eftersom lånet är slutbetalt enligt planen.", "ended"
    amort, interest = row["amort"], row["interest"]
    if balance is None or calc.debt_payment_amount(amort, interest) != row["budget"]:
        return row, (f"{label} fortsätter med samma belopp. Slutbetalningen kan inte beräknas eftersom "
                     "lånets saldo eller fördelningen mellan ränta och amortering är okänd. "
                     "Kontrollera lånet."), "unknown"
    if (amort or 0) < balance:
        return row, None, None
    row = dict(row, amort=balance, budget=calc.debt_payment_amount(balance, interest))
    return row, (f"{label} slutbetalas i {period_name(dst)} med {money.fmt(row['budget'])}, "
                 f"varav ränta {money.fmt(interest or 0)} och amortering {money.fmt(balance)}. "
                 "Kontrollera beloppet mot långivaren."), "final"


def planned_payment(row, dst):
    """En föreslagen lånebetalning som underlag för nästa månads saldo."""
    return dict(row, year=dst[0], month=dst[1], actual=None, paid=0)


def prior_budget(conn, until):
    """Följ prognosen fram till, men inte in i, vald månad. Skriv aldrig antagna betalningar."""
    saved = conn.execute("SELECT year,month FROM months WHERE (year,month)<(?,?) ORDER BY year,month",
                         until).fetchall()
    basis, planned = None, []
    for pos, (year, month) in enumerate(saved):
        basis, _ = next_basis(conn, basis, *calc.load_month(conn, year, month))
        end = tuple(saved[pos + 1]) if pos + 1 < len(saved) else until
        start = (year, month + 1) if month < 12 else (year + 1, 1)
        if start >= end:
            continue
        # I en lucka utan sparade månader räcker det att föra vidare summan
        # av amorteringarna. Nytt ingångssaldo och avläsningar bryter kedjan.
        rates = {}
        for row in basis["rows"]:
            did = row.get("debt_id")
            if did and row["kind"] == "debt_payment" and row["budget"]:
                rates[did] = rates.get(did, 0) + (row["amort"] or 0)
        for did, monthly in rates.items():
            if monthly <= 0:
                continue
            debt = conn.execute("SELECT * FROM debts WHERE id=?", (did,)).fetchone()
            if not debt or calc.archived_in_year(conn, debt, end[0]):
                continue
            first = max(start, calc.opening_period(conn, "debts", debt) or start)
            read = conn.execute("SELECT year,month FROM debt_balances WHERE debt_id=? AND (year,month)>=(?,?) "
                                "AND (year,month)<(?,?) ORDER BY year DESC,month DESC LIMIT 1",
                                (did, *first, *end)).fetchone()
            if read:
                y, m = read
                first = (y, m + 1) if m < 12 else (y + 1, 1)
            count = 12 * (end[0] - first[0]) + end[1] - first[1]
            if count <= 0:
                continue
            balance = calc.debt_before_payment(conn, did, first, planned)
            if balance is None or balance <= 0:
                continue
            amount = min(balance, monthly * count)
            planned.append(planned_payment(dict(kind="debt_payment", debt_id=did, budget=amount,
                                                 amort=amount, interest=0, method="", due_date=None), first))
    return basis, planned


def gap_notes(items, planned):
    ids = {i["debt_id"] for i in planned}
    return sorted({f'{i["label"]} har luckor i budgeten. Förslaget räknar med amortering även i saknade '
                   'månader. Kontrollera återstående skuld. Inga betalningar sparas för luckorna.'
                   for i in items if i["kind"] == "debt_payment" and i.get("debt_id") in ids})


def month_locks(conn):
    """Gemensamt skydd vid kopiering och ändringar i flera månader."""
    locked = {}
    for year, month in conn.execute(
            "SELECT CAST(substr(valued_on,1,4) AS INTEGER), CAST(substr(valued_on,6,2) AS INTEGER) "
            "FROM investment_values"):
        locked[year, month] = "Avläst fondvärde"
    for table, reason in (("debt_balances", "Avläst lånesaldo"), ("reserve_checks", "Avstämd månad")):
        for period in conn.execute(f"SELECT DISTINCT year,month FROM {table}"):
            locked[tuple(period)] = reason
    for period in conn.execute("SELECT year,month FROM months JOIN meta ON key='month-status-'||months.id "
                               "WHERE value='done'"):
        locked[tuple(period)] = "Klar månad"
    return locked


def copy_lock(conn, dst):
    reason = month_locks(conn).get(tuple(dst))
    if not reason and conn.execute("SELECT 1 FROM account_transfers WHERE year=? AND month=?", dst).fetchone():
        reason = "Intern överföring"
    return f"{reason}. Kopiering till {period_name(dst)} är spärrad." if reason else None


def preview(conn, src, dst, mode="full", selected=None, once=False, fill_empty=False,
            *, year_choices=None, excluded=(), planned=()):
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
    rows, conflicts, notes, choices, loans = [], [], [], [], []
    resume = []
    if source and tuple(src) < tuple(dst):
        items += resumed_rows(conn, src, items)
    if year_choices is None and any(i.get("debt_id") for i in items):
        _, planned = prior_budget(conn, dst)
        notes.extend(gap_notes(items, planned))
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
    contracts = [] if not source else list(charges(conn, dst, existing, warnings=notes))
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
    # Före 1.0.7 kunde ett nytt schema återanvända numret från en frikopplad rad.
    keys = {i["series_key"] for i in existing if not i["subscription_id"]}
    names = {signature(i) for i in existing + contracts}
    payroll = calc.payroll_id(conn, dst[0], calc.accounts_by_id(conn))
    archived_accounts, archived_debts = archived_links(conn, dst[0])
    for i in items:
        if payroll and i["kind"] == "savings_transfer" and i["account_id"] == payroll:
            notes.append(f"{i['label']} hoppas över eftersom mottagaren är lönekontot.")
            continue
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
        if i.get("payment_group"):
            row["payment_group"] = i["payment_group"]
        row["series_key"] = i["series_key"] or f"rad-{i['id']}"
        if (
            row["series_key"] in keys
            or signature(i) in names
            or contract_match(i, contracts)
            or contract_match(i, booked)
        ):
            # Spara en hänvisning, aldrig en extra betalning. Hämta inte tillbaka
            # borttagna rader eller sådana som användaren själv har valt bort.
            if (tuple(src) < tuple(dst) and mode != "select" and i["recurring"]
                    and i["id"] not in excluded and i["budget"] > 0):
                for charge in contracts:
                    sid = charge["subscription_id"]
                    if contract_match(i, [charge]) and conn.execute(
                            "SELECT 1 FROM subscriptions WHERE id=? AND cycle IN ('once','lifetime')", (sid,)).fetchone():
                        resume.append(dict(schedule=sid, origin=i.get("origin", src), id=i["id"],
                                           revision=recurring_revision(i)))
                        notes.append(f"{i['label']} har en engångsbetalning denna månad. "
                                     "Den återkommande raden föreslås igen vid nästa kopiering.")
                        break
            conflicts.append(i["label"])
            continue
        others = separate_allocs(i, items, existing)
        if others and mode != "select":
            conflicts.append(i["label"])
            notes.append(f"{i['label']} hoppas över. Reserven har redan "
                         f"{money.fmt(sum(map(calc.eff, others)))} i {period_name(dst)}. Använd Välj poster "
                         "om beloppet är en extra delbetalning.")
            continue
        origin = i.get("origin", src)
        active = scheduled_names(conn, dict(year=origin[0], month=origin[1]), dst) if "origin" in i else scheduled
        if mode != "select" and follows_schedule(i, active):
            notes.append(f"{i['label']} följer betalningsschemat och har ingen ny debitering denna månad.")
            continue
        if year_choices is not None:
            year_choices[i["id"]] = dict(label=i["label"], budget=i["budget"], state="off", amount=0)
            if i["id"] in excluded:
                continue
        if others:
            notes.append(f"{i['label']} läggs till utöver {money.fmt(sum(map(calc.eff, others)))} "
                         "som redan är avsatt till samma reserv.")
        row, message, state = loan_payment(conn, row, dst, [*planned, *(planned_payment(r, dst) for r in rows)])
        if message:
            notes.append(message)
            loans.append(dict(label=i["label"], state=state, text=message))
        if year_choices is not None:
            year_choices[i["id"]].update(state="copy" if row else "ended", amount=row["budget"] if row else 0)
        if not row:
            continue
        if "origin" in i:
            notes.append(f"{i['label']} återupptas från {period_name(origin)} efter en engångsbetalning.")
        if i["due_date"]:
            date, day, offset, kept = move_due_date(i, origin, dst)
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
        fx = copied_fx(i) if row["budget"] == i["budget"] else None
        if fx:
            row["budget_fx"] = i["budget_fx"]
            notes.append(f"{i['label']} kopieras som {money.fmt(i['budget'])}. Underlaget "
                         f"{money.fmt(fx['amount'], False)} {fx['currency']} och kursen"
                         f"{' från ' + fx['date'] if fx.get('date') else ''} behålls. Ingen ny kurs hämtas.")
        rows.append(row)
    for row in contracts:
        if charge_conflict(conn, row, existing, notes):
            conflicts.append(row["label"])
        else:
            rows.append(row)
    names_by_account = {}
    for row in rows:
        if row["kind"] == "reserve_alloc" and row["account_id"]:
            names_by_account.setdefault(row["account_id"], []).append(row["label"])
    split_allocs = [", ".join(labels) for labels in names_by_account.values() if len(labels) > 1]
    notes += [f"Flera avsättningar går till samma reserv – {labels}. Kontrollera att de är delbetalningar."
              for labels in split_allocs]
    data = dict(
        blocked=copy_lock(conn, dst) if source else None,
        src=src,
        dst=dst,
        loans=loans,
        split_allocs=split_allocs,
        fields=fields,
        rows=rows,
        conflicts=conflicts,
        resume=resume,
        notes=notes,
        choices=choices,
        can_fill=can_fill,
        created=not target,
    )
    data["revision"] = digest([data, target, existing])
    return data


def month_exclusions(value):
    """Månader som väljs bort per rad, {"radnummer": [månad, …]}. JSON har bara textnycklar."""
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(
            isinstance(key, str) and key.isdecimal() and len(key) < 19 and isinstance(months, list)
            and all(type(m) is int and 1 <= m <= 12 for m in months) for key, months in value.items()):
        raise ValueError("Ogiltigt val av månader.")
    return {int(key): sorted(set(months)) for key, months in value.items()}


def year_choice(iid, months):
    """Radens verkliga kopior. En slutbetalning kan ha ett annat belopp än källan."""
    first = next(iter(months.values()))
    amounts = [c["amount"] for c in months.values() if c["state"] == "copy"]
    return dict(id=iid, label=first["label"], budget=first["budget"], count=len(amounts), total=sum(amounts),
                even=all(a == first["budget"] for a in amounts),
                months=[dict(month=m, state=c["state"], amount=c["amount"]) for m, c in months.items()])


def preview_year(conn, src, excluded=(), excluded_months=None):
    """Samma källa för varje ny månad. Redan sparade månader deltar aldrig i kopieringen.

    excluded utesluter en rad hela året, excluded_months bara i angivna månader.
    """
    if not isinstance(excluded, (list, tuple)) or any(type(i) is not int for i in excluded):
        raise ValueError("Ogiltigt val av månadsrader.")
    excluded = set(excluded)
    skipped = month_exclusions(excluded_months)
    year = src[0] + 1
    source, items = calc.load_month(conn, *src)
    if not source or year > 2200:
        raise ValueError("Välj en befintlig månad före år 2200.")
    existing = {m for m, in conn.execute("SELECT month FROM months WHERE year=?", (year,))}
    template = without_archived(conn, recurring_rows(items), year)
    _, planned = prior_budget(conn, (year, 1)) if any(i.get("debt_id") for i in template) else (None, [])
    plans = []
    months = []
    accounts = calc.accounts_by_id(conn)
    choices = {}
    warnings = set(gap_notes(template, planned))
    for m in range(1, 13):
        if m in existing:
            partial = partly_filled(conn, template, *calc.load_month(conn, year, m))
            if partial:
                warnings.add(f"{period_name((year, m)).capitalize()} finns redan men verkar delvis ifylld. "
                             "Månaden hoppas över. Använd Komplettera om resten av budgeten saknas.")
            months.append(dict(month=m, exists=True, partial=partial))
            continue
        picks = {}
        plan = preview(conn, src, (year, m), mode="recurring", year_choices=picks, planned=planned,
                       excluded=excluded | {iid for iid, off in skipped.items() if m in off})
        if plan["blocked"]:
            warnings.add(plan["blocked"])
            months.append(dict(month=m, exists=True, partial=False, blocked=plan["blocked"]))
            continue
        plan["fields"]["note"] = ""
        plans.append(plan)
        for iid, pick in picks.items():
            choices.setdefault(iid, {})[m] = pick
        rows = [dict(row, actual=None, paid=0) for row in plan["rows"]]
        planned += [planned_payment(row, (year, m)) for row in plan["rows"] if row.get("debt_id")]
        summary = calc.summarize(plan["fields"], rows, accounts, projection=True)
        if any(calc.debit_status(i, dict(year=year, month=m)) == "automatic" for i in rows):
            warnings.add("Passerade autogiron räknas direkt och kan påverka bokförda saldon.")
        warnings.update(loan["text"] for loan in plan["loans"] if loan["state"] != "ended")
        warnings.update(f"Flera avsättningar går till samma reserv varje månad – {labels}. "
                        "Kontrollera att de är delbetalningar." for labels in plan["split_allocs"])
        if any(i.get("subscription_id") for i in rows):
            warnings.add("Senare prisändringar och uppsägningar ändrar inte sparade månadsrader.")
        months.append(dict(month=m, exists=False, income=summary["income_total"],
                           bills=summary["bills_total"], reserves=summary["allocs_total"],
                           disposable=summary["disposable"], notes=plan["notes"],
                           rows=[{k: row.get(k) for k in ("label", "budget", "due_date", "kind")}
                                 for row in rows]))
    if plans and any(m > plans[0]["dst"][1] for m in existing):
        warnings.add("Nya månader kan påverka saldon som förs vidare till befintliga månader.")
    if plans and conn.execute("SELECT 1 FROM import_batches WHERE year=? AND undone=0", (year,)).fetchone():
        warnings.add("Kopieringen kan hindra dig från att ångra en tidigare Excel-import för året.")
    return dict(year=year, months=months, count=len(plans), gross=source["gross"],
                living_budget=source["living_budget"], warnings=sorted(warnings),
                choices=[year_choice(iid, picked) for iid, picked in choices.items()],
                revision=digest([source, items, plans, sorted(warnings), sorted(excluded), skipped])), plans


def newly_debited(row, dst, state):
    period = dict(year=dst[0], month=dst[1])
    return (calc.debit_status(row, period) == "automatic" and
            (not state.get("copied_on") or calc.debit_status(row, period, state["copied_on"]) != "automatic"))


def year_undo_preview(conn, dst):
    """Ta bara med orörda månader från just denna kopiering."""
    year, _ = dst
    copies = {m: json.loads(value) for m, value in conn.execute(
        "SELECT m.month,p.value FROM months m JOIN meta p ON p.key='copy-'||m.year||'-'||m.month "
        "WHERE m.year=?", (year,))}
    batch = copies.get(dst[1], {}).get("batch")
    if not batch:
        raise ValueError("Månaden saknar en årskopiering att ångra.")
    months = []
    for m, state in sorted(copies.items()):
        if state.get("batch") != batch:
            continue
        month, rows = calc.load_month(conn, year, m)
        # En kopia från före fliknamnen har samma innehåll som ett tomt fliknamn.
        copied = [{"payment_group": None, **r} for r in state["rows"]]
        if month != state["month"] or rows != copied or any(newly_debited(r, (year, m), state) for r in rows):
            continue
        if conn.execute(
                "SELECT 1 FROM meta WHERE key=? UNION ALL "
                "SELECT 1 FROM account_transfers WHERE year=? AND month=? UNION ALL "
                "SELECT 1 FROM reserve_checks WHERE year=? AND month=? UNION ALL "
                "SELECT 1 FROM debt_balances WHERE year=? AND month=? UNION ALL "
                "SELECT 1 FROM investment_values WHERE substr(valued_on,1,7)=? LIMIT 1",
                (f"month-status-{month['id']}", year, m, year, m, year, m, f"{year}-{m:02d}")).fetchone():
            continue
        months.append(m)
    return dict(year=year, months=months, revision=digest([batch, months]))


def lock_charge(conn, record):
    row = dict(record)
    if "rate" in row:
        row["fx_rate_id"] = subs.lock_rate_used(
            conn,
            row["orig_currency"],
            subs.parse_date(row["due_date"]),
            row.pop("rate"),
            row["fx_rate_id"],
        )
    return row


def insert(conn, mid, record):
    row = dict(lock_charge(conn, record), month_id=mid)
    return conn.execute(
        f"INSERT INTO items({','.join(row)}) VALUES({','.join('?' for _ in row)})",
        list(row.values()),
    ).lastrowid


def undo_key(dst):
    return f"copy-{dst[0]}-{dst[1]}"


def apply(conn, plan, *, batch=None):
    dst = plan["dst"]
    if plan["src"]:
        reason = plan.get("blocked") or copy_lock(conn, dst)
        if reason:
            raise ValueError(reason)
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
            copy_id=db.new_series(), copied_on=calc.iso_today(), month=month if created else None, filled=plan["fields"] if filled else None,
            rows=[i for i in rows if i["id"] in ids]
        )
        retained = [] if created else saved_resume(conn, dst, [i for i in rows if i["id"] not in ids])
        if plan.get("resume") or retained:
            charges = {r["subscription_id"]: r["id"] for r in state["rows"] if r["subscription_id"]}
            state["resume"] = retained + [dict(ref, charge=charges[ref["schedule"]]) for ref in plan.get("resume", [])
                                          if ref["schedule"] in charges]
        if batch:
            state["batch"] = batch
            # Behåll tidigare kurser. En ny reservkurs hör till just denna kopia.
            fallback = {p["subscription_id"] for p in plan["rows"]
                        if p.get("subscription_id") and p.get("fx_rate_id") is None}
            state["new_rates"] = sorted({r["fx_rate_id"] for r in state["rows"]
                                         if r["fx_rate_id"] and r["subscription_id"] in fallback})
        conn.execute(
            "INSERT OR REPLACE INTO meta VALUES(?,?)",
            (undo_key(dst), json.dumps(state)),
        )
    return dict(month_id=mid, created=created, added=len(ids))


def undo_preview(conn, dst):
    """Precis det underlag som användaren bekräftar, även vid ändring i en annan flik."""
    value = conn.execute("SELECT value FROM meta WHERE key=?", (undo_key(dst),)).fetchone()
    if not value:
        return None
    state = json.loads(value[0])
    if state.get("reset"):
        return None
    month, rows = calc.load_month(conn, *dst)
    if not month:
        return None
    status = conn.execute("SELECT value FROM meta WHERE key=?", (f"month-status-{month['id']}",)).fetchone()
    blocked = None
    if status and status[0] == "done":
        blocked = "Månaden är klar. Välj Påbörjad om du vill öppna den igen."
    elif conn.execute("SELECT 1 FROM account_transfers WHERE year=? AND month=?", dst).fetchone():
        blocked = "Månaden har en intern överföring. Kopieringen är skyddad."
    elif conn.execute("SELECT 1 FROM reserve_checks WHERE year=? AND month=?", dst).fetchone():
        blocked = "Månaden har ett avstämt saldo. Kopieringen är skyddad."
    elif conn.execute("SELECT 1 FROM debt_balances WHERE year=? AND month=? UNION ALL "
                      "SELECT 1 FROM investment_values WHERE substr(valued_on,1,7)=? LIMIT 1",
                      (*dst, "%04d-%02d" % tuple(dst))).fetchone():
        blocked = "Månaden har ett avläst lånesaldo eller fondvärde. Kopieringen är skyddad."
    copied = {r["id"]: {"payment_group": None, **r} for r in state["rows"]}
    remove = [r for r in rows if r == copied.get(r["id"]) and not newly_debited(r, dst, state)]
    fields = [k for k in ("gross", "living_budget") if state.get("filled") and
              month[k] and month[k] == state["filled"][k]]
    ids = [r["id"] for r in remove]
    return dict(revision=digest([dst, state, month, rows, status[0] if status else None, blocked, ids]),
                blocked=blocked, batch=bool(state.get("batch")), fields=fields,
                rows=[dict(id=r["id"], label=r["label"], budget=r["budget"]) for r in remove],
                delete_month=month == state.get("month") and len(remove) == len(rows),
                new_rates=state.get("new_rates", []))


def undo(conn, dst, proposal=None):
    plan = proposal or undo_preview(conn, dst)
    if not plan:
        raise ValueError("Ingen kopiering att ångra")
    if plan["blocked"]:
        raise ValueError(plan["blocked"])
    mid = conn.execute("SELECT id FROM months WHERE year=? AND month=?", dst).fetchone()[0]
    conn.executemany("DELETE FROM items WHERE id=? AND month_id=?", [(i["id"], mid) for i in plan["rows"]])
    for rid in plan["new_rates"]:
        conn.execute("DELETE FROM fx_rates WHERE id=? AND source='reserv' AND NOT EXISTS "
                     "(SELECT 1 FROM items WHERE fx_rate_id=?)", (rid, rid))
    for field in plan["fields"]:
        conn.execute(f"UPDATE months SET {field}=0 WHERE id=?", (mid,))
    if plan["delete_month"]:
        conn.execute("DELETE FROM months WHERE id=? AND NOT EXISTS(SELECT 1 FROM items WHERE month_id=?)",
                     (mid, mid))
    forget_copy(conn, dst, keep_rows=not plan["delete_month"])


def recurring_rows(items):
    return [i for i in items if eligible(i) and i["recurring"]]


def partly_filled(conn, template, month, items):
    """Saknar månaden större delen av den budget som den skulle ersätta?

    En inkomst- eller utgiftsgrupp som försvinner helt räknas alltid som en lucka. En rad på
    noll kronor är däremot ett val, liksom när användaren själv har markerat månaden som klar.
    """
    if conn.execute("SELECT 1 FROM meta WHERE key=? AND value='done'",
                    (f"month-status-{month['id']}",)).fetchone():
        return False
    own = recurring_rows(items)
    present = own + [i for i in items if i["subscription_id"]]
    for kinds in (calc.INCOME_KINDS, calc.BILL_KINDS):
        if any(i["kind"] in kinds for i in template) and not any(i["kind"] in kinds for i in present):
            return True
    if len(own) >= len(template):
        return False
    return 2 * sum(any(same_item(i, t) for i in present) for t in template) <= len(template)


def merge_template(template, items):
    """Lägg en delvis ifylld månad ovanpå tidigare budget. Månadens egna rader gäller först."""
    # En fristående engångspost ersätter bara sin egen månad. Samma serie kan avslutas.
    stopped = {i["series_key"] for i in items if not i["recurring"] and i["series_key"]}
    items = recurring_rows(items)
    salaries = [[i for i in rows if i["kind"] == "net_salary"] for rows in (template, items)]
    one_salary = all(len(rows) == 1 for rows in salaries)
    kept = []
    for old in template:
        if (old["series_key"] in stopped or any(same_item(i, old) for i in items) or separate_allocs(old, template, items)
                or (one_salary and old["kind"] == "net_salary")):
            continue
        kept.append(old)
    return kept + items


def next_basis(conn, basis, month, items):
    """Underlaget efter en sparad månad. Läser bara, månadens egna uppgifter ändras aldrig."""
    period = month["year"], month["month"]
    items = items + resumed_rows(conn, period, items)
    template = without_archived(conn, basis["rows"], month["year"]) if basis else []
    if basis and partly_filled(conn, template, month, items):
        rows = [dict(i, origin=i.get("origin", period)) for i in merge_template(template, items)]
        fields = {k: month[k] or basis["month"][k] for k in ("gross", "living_budget")}
        return dict(basis, month=dict(basis["month"], **fields), rows=rows,
                    living_origin=period if month["living_budget"] else basis["living_origin"],
                    partial=[*basis["partial"], period]), True
    return dict(month=month, period=period, living_origin=period, partial=[],
                rows=[dict(i, origin=i.get("origin", period)) for i in recurring_rows(items)]), False


def basis_warnings(basis):
    return [f"{period_name(p).capitalize()} verkar delvis ifylld och visas med sina egna belopp. "
            f"Prognosen för senare månader bygger på {period_name(basis['period'])} och tar med de "
            "återkommande poster som månaden innehåller. Komplettera månaden eller markera den som klar "
            "om den ska gälla som ny budget." for p in basis["partial"]]


def forecast(conn, year):
    """Fyll bara luckor efter senaste budget. Lagda rader ersätter antaganden.

    planned   månaden är sparad och visas med sina egna rader
    partial   den sparade månaden är delvis ifylld och ersätter inte hela underlaget
    basis     {year, month, partial} för en beräknad månad, annars None
    warnings  besked om underlag och lån som användaren behöver granska
    """
    accounts = calc.accounts_by_id(conn)
    basis, planned = prior_budget(conn, (year, 1))
    archived_accounts, archived_debts = archived_links(conn, year)
    result = []
    for m in range(1, 13):
        schedule_warnings, warnings = [], []
        partial, source = False, None
        month, items = calc.load_month(conn, year, m)
        base = month
        if month:
            basis, partial = next_basis(conn, basis, month, items)
        else:
            template = basis["rows"] if basis else []
            base = basis and basis["month"]
            if basis:
                source = dict(year=basis["period"][0], month=basis["period"][1],
                              partial=[dict(year=y, month=n) for y, n in basis["partial"]])
                warnings += basis_warnings(basis)
            scheduled = {p: scheduled_names(conn, dict(year=p[0], month=p[1]), (year, m))
                         for p in {i["origin"] for i in template}}
            proposed = [
                dict(i, actual=None, paid=0)
                for i in template
                if not follows_schedule(i, scheduled[i["origin"]])
                and i.get("account_id") not in archived_accounts and i.get("debt_id") not in archived_debts
            ]
            items = []
            for i in proposed:
                i, message, state = loan_payment(conn, i, (year, m), planned)
                if message and state != "ended":
                    warnings.append(message)
                if i:
                    items.append(i)
                    if i.get("debt_id"):
                        planned.append(planned_payment(i, (year, m)))
            # Befintlig månad är användarens plan, även om avtal saknas där.
            contracts = list(charges(conn, (year, m), items, warnings=schedule_warnings))
            items = [i for i in items if not contract_match(i, contracts)] + contracts
        sm = calc.summarize(base, items, accounts, projection=not month)
        result.append(
            dict(
                month=m,
                planned=bool(month), schedule_warnings=schedule_warnings,
                partial=partial, basis=source, warnings=warnings,
                living=sm["living_budget"],
                allocations=sm["allocs_total"],
                living_origin=basis["living_origin"] if basis else None,
                next_living=basis["month"]["living_budget"] if basis else 0,
                entries=forecast_entries(items, (year, m) if month else None),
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


def forecast_entries(items, period):
    """Samma tecken och undantag som i det samlade kassaflödet."""
    result = []
    today = calc.iso_today()
    for item in items:
        kind = item["kind"]
        value = calc.eff(item)
        credit = calc.is_credit_purchase(item)
        cash = 0 if kind == calc.ALLOC_KIND or credit else value if kind in calc.INCOME_KINDS else -value
        result.append(dict(
            label=item["label"], kind=kind, id=item.get("id"), origin=period or item.get("origin"),
            amount=value, cash=cash, credit=credit, budget=item["budget"],
            actual=cash if period and calc.booked(item, dict(year=period[0], month=period[1]), today) else 0,
        ))
    return result


def compare_months(conn, first, second):
    """Jämför effektiva belopp. Behåll källraderna även vid namnlikhet."""
    accounts = calc.accounts_by_id(conn)
    columns = []
    groups = {}
    for index, period in enumerate((first, second)):
        month, items = calc.load_month(conn, *period)
        if not month:
            columns.append(None)
            continue
        totals = calc.summarize(month, items, accounts)
        columns.append({k: totals[k] for k in calc.METRICS})
        for item in items:
            key = signature(item)
            pair = groups.setdefault(key, [[], []])
            pair[index].append(dict(id=item["id"], kind=item["kind"], label=item["label"],
                                    amount=calc.eff(item), source_ref=item.get("source_ref")))
    diffs = []
    if all(columns):
        for (kind, _, aid, did), pair in groups.items():
            if sorted(r["amount"] for r in pair[0]) == sorted(r["amount"] for r in pair[1]):
                continue
            values = [sum(r["amount"] for r in side) if side else None for side in pair]
            diffs.append(dict(kind=kind, label=(pair[0] or pair[1])[0]["label"], rows=pair,
                              amounts=values, difference=(values[1] or 0) - (values[0] or 0)))
    return dict(columns=columns, changes=diffs)
