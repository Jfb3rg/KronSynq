"""Ekonomisk kärna: månadssammanställning med formler, reserver, skulder, kassaflöde och årsvy.

Alla belopp är heltal i ören. Principer:
* Budgetvyn räknar avsättningar till reserver som kostnad (de minskar disponibelt).
* Betalningar ur reserv och kreditkortsfakturor är verkliga betalningar i kassaflödet men belastar
  aldrig disponibelt en gång till (kostnaden är redan budgeterad via avsättningen / de bokförda köpen).
"""
import datetime as dt
import math
import re
from decimal import Decimal, InvalidOperation

from . import money, subs
from .db import get_or_create_month, reserve_id

INCOME_KINDS = ("net_salary", "other_income", "benefit")
BILL_GROUPS = {
    "fixed": ("bill", "debt_payment"),
    "subs": ("card_sub",),
    "autogiro": ("autogiro", "savings_transfer"),
}
BILL_KINDS = sum(BILL_GROUPS.values(), ())
ALLOC_KIND = "reserve_alloc"
CASHFLOW_ONLY = ("reserve_payment", "card_invoice")
ALL_KINDS = INCOME_KINDS + BILL_KINDS + (ALLOC_KIND,) + CASHFLOW_ONLY
OUTFLOW_KINDS = BILL_KINDS + CASHFLOW_ONLY

KIND_LABEL = {
    "net_salary": "Utbetald lön", "other_income": "Övrig nettoinkomst", "benefit": "Bidrag",
    "bill": "Fast räkning", "debt_payment": "Lånebetalning", "card_sub": "Abonnemang",
    "autogiro": "Autogiro", "savings_transfer": "Sparöverföring",
    "reserve_alloc": "Avsättning till reserv", "reserve_payment": "Betalning ur reserv",
    "card_invoice": "Kreditkortsfaktura",
}
METHODS = ("autogiro", "e-faktura", "kort", "kreditkort", "swish", "manuell", "övrigt", "")


# Äldre månadsblad skiljer inte lån från andra räkningar. Etiketten
# styr bara placeringen i översikten, aldrig amortering eller skuldsaldo.
LOAN_LABEL = re.compile(r"\b(?:bil|bo|privat|studie|bank|bostads)?lån\s*$", re.I)


def display_kind(item):
    if item["kind"] in ("bill", "autogiro") and LOAN_LABEL.search(item.get("label") or ""):
        return "debt_payment"
    return item["kind"]


def payment_class(item):
    if item.get("payment_class"):
        return item["payment_class"]
    return "lenses" if re.search(r"\b(?:kontakt)?lins(?:er|erna|abonnemang)?\b", item.get("label",""), re.I) else "tax"


def simple_transport(conn, account, until=None):
    """Ett senare uttag ska inte slå på reservvyn för äldre perioder."""
    if account["kind"] != "reserve" or account["purpose"] != "transport":
        return False
    if account["separate"] or any(account[k] is not None for k in ("opening", "goal", "annual_cost")):
        return False
    limit = until or (9999, 12)
    return not conn.execute(
        "SELECT 1 FROM reserve_checks WHERE account_id=? AND (year,month)<=(?,?) UNION ALL "
        "SELECT 1 FROM items i JOIN months m ON m.id=i.month_id "
        "WHERE i.account_id=? AND i.kind='reserve_payment' AND (m.year,m.month)<=(?,?) LIMIT 1",
        (account["id"], *limit, account["id"], *limit),
    ).fetchone()


def is_credit_purchase(item):
    return item["kind"] in BILL_KINDS and item.get("method") == "kreditkort"


def eff(item):
    """Effektivt belopp: utfall om angivet, annars budget."""
    return item["actual"] if item["actual"] is not None else item["budget"]


def _f(ore):
    return money.fmt(ore)


def _formula(name, terms, result, op="+"):
    """terms: [(etikett, belopp, tecken)] -> {'text', 'terms', 'result'}"""
    parts = []
    for i, (lab, amt, sign) in enumerate(terms):
        s = f"{lab} {_f(amt)}"
        parts.append(s if i == 0 and sign == "+" else f"{'+' if sign == '+' else '−'} {s}")
    text = f"{name} = " + (" ".join(parts) if parts else "0") + f" = {_f(result)}"
    return {"name": name, "text": text, "result": result,
            "terms": [{"label": lab, "amount": amt, "sign": sign} for lab, amt, sign in terms]}


def load_month(conn, year, month):
    m = conn.execute("SELECT * FROM months WHERE year=? AND month=?", (year, month)).fetchone()
    if not m:
        return None, []
    items = [dict(r) for r in conn.execute(
        "SELECT * FROM items WHERE month_id=? ORDER BY sort, id", (m["id"],))]
    return dict(m), items


def accounts_by_id(conn):
    return {r["id"]: dict(r) for r in conn.execute("SELECT * FROM accounts")}


def weeks_per_month(conn):
    r = conn.execute("SELECT value FROM settings WHERE key='weeks_per_month'").fetchone()
    try:
        w = int(r["value"]) if r else 4
    except ValueError:
        w = 4
    return w if 1 <= w <= 6 else 4


def idle_subscription(item):
    """En öppen nollrad kan användas igen. Även noll är ett uttryckligt utfall."""
    return (item["kind"] == "card_sub" and not item.get("subscription_id") and not item.get("paid")
            and item.get("actual") is None and item["budget"] == 0)


def direct_debit(item):
    """Ett uttryckligt betalsätt har företräde framför gruppens standard."""
    return item["kind"] in OUTFLOW_KINDS and (item.get("method") == "autogiro" or
            (item["kind"] == "autogiro" and not item.get("method")))


def debit_status(item, period, today=None):
    """Beräknas vid läsning. Import, utfall och sparade betalmarkeringar lämnas orörda."""
    if not direct_debit(item):
        return None
    if item["actual"] is not None or item["paid"]:
        return "recorded"
    if not item["budget"]:
        return "empty"
    today = today or iso_today()
    # Ett gammalt förfallodatum får aldrig tidigarelägga en framtida månads betalning.
    if not period or not period.get("year") or not period.get("month"):
        return "pending"
    start = f"{period['year']:04d}-{period['month']:02d}-01"
    return "automatic" if max(start, item.get("due_date") or start) <= today else "pending"


def payment_state(item, debit):
    """Gemensamt underlag för betalningslistor, antal och belopp."""
    if item["kind"] not in OUTFLOW_KINDS or is_credit_purchase(item) or eff(item) == 0:
        return None
    if debit == "pending":
        return "pending"
    if item["paid"] or debit in ("automatic", "recorded"):
        return "paid"
    return "unpaid"


def booked(item, period, today=None):
    """För en manuell utbetalning anger utfall beloppet och bocken betalningen."""
    if item["kind"] in OUTFLOW_KINDS and not is_credit_purchase(item):
        return bool(item["paid"] or debit_status(item, period, today) in ("automatic", "recorded"))
    return bool(item["paid"] or item["actual"] is not None)


def summarize(month, items, accounts, weeks=4, *, projection=False):
    """Månadens budget, formler och kassaflöde. Ren funktion (ingen databas)."""
    month = month or {"gross": 0, "living_budget": 0}
    period = None if projection else month
    today = iso_today()
    by = {}
    for it in items:
        by.setdefault(it["kind"], []).append(it)

    def total(kinds):
        return sum(eff(i) for k in kinds for i in by.get(k, []))

    inc = {k: total((k,)) for k in INCOME_KINDS}
    income_total = sum(inc.values())
    groups = {g: total(ks) for g, ks in BILL_GROUPS.items()}
    bills_total = sum(groups.values())
    savings_part = total(("savings_transfer",))
    transfers_to_savings = by.get("savings_transfer", [])
    savings_budget = sum(i["budget"] for i in transfers_to_savings)
    savings_booked = [i for i in transfers_to_savings if booked(i, period, today)]
    savings_actual = sum(map(eff, savings_booked))
    debt_part = total(("debt_payment",))
    display = dict.fromkeys(BILL_KINDS, 0)
    for k in BILL_KINDS:
        for i in by.get(k, []):
            display[display_kind(i)] += eff(i)
    other_income_total = inc["other_income"] + inc["benefit"]
    left = income_total - bills_total

    allocs = {"transport": 0, "tax": 0, "other": 0}
    for it in by.get(ALLOC_KIND, []):
        acc = accounts.get(it.get("account_id")) or {}
        p = acc.get("purpose") if acc.get("purpose") in ("transport", "tax") else "other"
        allocs[p] += eff(it)
    allocs_total = sum(allocs.values())
    disposable = left - allocs_total
    living = month.get("living_budget") or 0
    extra = disposable - living
    per_week = money.div_round(living, weeks) if weeks else 0
    disp_week = money.div_round(disposable, weeks) if weeks else 0

    payments = {"unpaid": [], "paid": [], "pending": []}
    automatic, confirmed = [], []
    for item in items:
        debit = debit_status(item, period, today)
        state = payment_state(item, debit)
        if state:
            payments[state].append(item)
        if debit == "automatic":
            automatic.append(item)
        elif state == "paid":
            confirmed.append(item)
    unpaid, paid, upcoming = payments["unpaid"], payments["paid"], payments["pending"]
    remaining = sum(eff(i) for i in unpaid)
    paid_total = sum(map(eff, paid))
    reserve_payments = sum(eff(i) for i in by.get("reserve_payment", []))
    card_invoices = sum(eff(i) for i in by.get("card_invoice", []))

    fx = {}
    fx["income"] = _formula("Nettoinkomster", [
        ("Utbetald lön", inc["net_salary"], "+"), ("Övrigt netto", inc["other_income"], "+"),
        ("Bidrag", inc["benefit"], "+")], income_total)
    fx["other_income"] = _formula("Övriga inkomster", [
        ("Övrigt netto", inc["other_income"], "+"), ("Bidrag", inc["benefit"], "+")], other_income_total)
    fx["bills"] = _formula("Räkningar", [
        ("Fasta räkningar", display["bill"], "+"), ("Lån", display["debt_payment"], "+"),
        ("Abonnemang", groups["subs"], "+"), ("Autogiro", display["autogiro"], "+"),
        ("Sparande", savings_part, "+")], bills_total)
    fx["left"] = _formula("Kvar efter räkningar", [
        ("Nettoinkomster", income_total, "+"), ("Räkningar", bills_total, "-")], left)
    fx["disposable"] = _formula("Disponibelt efter reserver", [
        ("Kvar efter räkningar", left, "+"), ("Transport", allocs["transport"], "-"),
        ("Skattereserv", allocs["tax"], "-")] + ([("Övriga reserver", allocs["other"], "-")] if allocs["other"] else []),
        disposable)
    fx["extra"] = _formula("Möjligt extra sparande", [
        ("Disponibelt", disposable, "+"), ("Levnadsbudget", living, "-")], extra)
    for key, label, amount, weekly in (("per_week", "Levnadsbudget", living, per_week),
                                       ("disposable_per_week", "Kvar att leva för", disposable, disp_week)):
        fx[key] = {"name": f"{label} per vecka", "result": weekly,
                   "text": f"{label} per vecka = {_f(amount)} / {weeks} veckor = {_f(weekly)}",
                   "terms": []}
    fx["remaining"] = _formula("Kvar att betala", [
        (i["label"] or KIND_LABEL[i["kind"]], eff(i), "+") for i in unpaid], remaining)

    # Samlat kassaflöde räknar externa betalningar en gång.
    cf_in = income_total
    on_credit = [i for i in items if is_credit_purchase(i)]
    credit_total = sum(eff(i) for i in on_credit)
    bank_bills = bills_total - credit_total
    cf_out = bank_bills + reserve_payments + card_invoices + living
    cashflow = {
        "in": cf_in, "bills_from_bank": bank_bills, "on_credit_card": credit_total,
        "card_invoices": card_invoices, "reserve_payments": reserve_payments,
        "living": living, "allocations_internal": allocs_total,
        "out": cf_out, "net": cf_in - cf_out,
    }
    fx["cashflow"] = _formula("Kassaflöde netto", [
        ("Inbetalningar", cf_in, "+"), ("Räkningar från kontot", bank_bills, "-"),
        ("Betalningar ur reserv", reserve_payments, "-"), ("Kreditkortsfakturor", card_invoices, "-"),
        ("Levnadskostnader (budget)", living, "-")], cashflow["net"])

    settled = [i for i in items if booked(i, period, today)]
    received = sum(eff(i) for i in settled if i["kind"] in INCOME_KINDS)
    spent = sum(eff(i) for i in settled if i["kind"] in OUTFLOW_KINDS and not is_credit_purchase(i))
    real = {"in": received, "out": spent, "net": received - spent}
    def separate_total(rows, kind):
        return sum(eff(i) for i in rows if i["kind"] == kind and
                   accounts.get(i.get("account_id"), {}).get("separate"))
    transfers = separate_total(settled, "reserve_alloc")
    direct = separate_total(settled, "reserve_payment")
    real.update(transfers=transfers, direct=direct, payroll_out=spent-direct+transfers,
                payroll_net=received-spent+direct-transfers)
    cashflow.update(transfers=separate_total(items,"reserve_alloc"),
                    direct=separate_total(items,"reserve_payment"))
    cashflow["payroll_out"] = cf_out - cashflow["direct"] + cashflow["transfers"]
    cashflow["payroll_net"] = cf_in - cashflow["payroll_out"]
    fx["real"] = _formula("Faktiskt kassaflöde", [("In", received, "+"), ("Ut", spent, "-")], real["net"])
    budget_bills = sum(i["budget"] for k in BILL_KINDS for i in by.get(k, []))
    actual_items = [i for k in BILL_KINDS for i in by.get(k, []) if i["actual"] is not None]
    for key, name, rows in (
        ("loans", "Varav lån", [i for i in items if display_kind(i) == "debt_payment"]),
        ("savings", "Sparande i räkningar", by.get("savings_transfer", [])),
        ("actual_bills", "Utfall räkningar", actual_items),
        ("paid_total", "Betalda och automatiskt medräknade poster", paid),
        ("confirmed", "Betalda poster", confirmed),
        ("auto_total", "Automatiskt medräknade autogiron", automatic),
        ("auto_pending", "Kommande autogiron", upcoming),
    ):
        fx[key] = _formula(name, [(i["label"], eff(i), "+") for i in rows], sum(map(eff, rows)))
    fx["savings_budget"] = _formula("Planerade sparöverföringar",
        [(i["label"], i["budget"], "+") for i in transfers_to_savings], savings_budget)
    fx["savings_actual"] = _formula("Bokförda sparöverföringar",
        [(i["label"], eff(i), "+") for i in savings_booked], savings_actual)
    for purpose, title in (("transport", "Transport"), ("tax", "Skattereserv och linser")):
        terms = [(i["label"], eff(i), "+") for i in by.get(ALLOC_KIND, [])
                 if (accounts.get(i.get("account_id")) or {}).get("purpose") == purpose]
        fx[purpose] = _formula(title, terms, allocs[purpose])
    return {
        "gross": month.get("gross") or 0,
        "income": inc, "income_total": income_total,
        "other_income_total": other_income_total,
        # Behåll de ursprungliga grupperna för kontrollsummor vid Excel-import.
        "fixed_only": display["bill"], "autogiro_only": display["autogiro"], "loans": display["debt_payment"],
        "bills": groups, "bills_total": bills_total,
        "savings_part": savings_part, "debt_part": debt_part,
        "savings_budget": savings_budget, "savings_actual": savings_actual,
        "consumption_part": bills_total - savings_part,
        "left": left, "allocs": allocs, "allocs_total": allocs_total,
        "disposable": disposable, "living_budget": living, "weeks": weeks,
        "per_week": per_week, "disposable_per_week": disp_week, "extra": extra,
        "auto_total": sum(map(eff, automatic)), "auto_pending": sum(map(eff, upcoming)),
        "remaining": remaining, "paid_total": paid_total, "unpaid_count": len(unpaid),
        "reserve_payments": reserve_payments, "card_invoices": card_invoices,
        "budget_bills": budget_bills,
        "actual_bills": sum(i["actual"] for i in actual_items), "actual_count": len(actual_items),
        "real": real, "cashflow": cashflow, "formulas": fx,
        "cashflow_remaining": {k: cashflow[k] - real[k] for k in
                               ("in", "out", "net", "payroll_net", "transfers", "direct")},
    }


def month_summary(conn, year, month):
    m, items = load_month(conn, year, month)
    accounts = accounts_by_id(conn)
    s = summarize(m, items, accounts, weeks_per_month(conn))
    # Interna flyttar påverkar bara lönekontots flöde, aldrig det samlade kassaflödet.
    primary = payroll_id(conn, year, accounts)
    if primary is not None:
        delta = conn.execute("SELECT COALESCE(SUM(CASE WHEN source=? THEN -amount ELSE amount END),0) "
                             "FROM account_transfers WHERE year=? AND month=? AND (source=? OR target=?)",
                             (primary, year, month, primary, primary)).fetchone()[0]
        for key in ("real", "cashflow"):
            s[key]["payroll_net"] += delta
            s[key]["internal_net"] = delta
        s["cashflow_remaining"]["internal_net"] = 0
    s["warnings"] = reserve_warnings(conn, year, month, items)
    return m, items, s


# ---------- Reserver och konton ----------

def _ym(y, m):
    return y * 12 + (m - 1)


def opening_period(conn, table, row):
    if row["opening_year"] and row["opening_month"]:
        return row["opening_year"], row["opening_month"]
    if row["opening"] is not None:
        saved = conn.execute("SELECT value FROM meta WHERE key=?",
                             (f"legacy-start-{table}-{row['id']}",)).fetchone()
        if saved:
            return tuple(map(int, saved[0].split("-")))
    return None


def payroll_id(conn, year, accounts):
    """Ett befintligt extra bankkonto ska aldrig ärva lönekontots flöden."""
    roles = dict(conn.execute(
        "SELECT a.id,m.value FROM accounts a JOIN meta m ON m.key='secondary-bank-'||a.id WHERE a.kind='bank'"))
    # Ett uttryckligt val gäller från valt år. Äldre år räknas med sin ursprungliga roll.
    active = [a["id"] for a in accounts.values() if a["kind"] == "bank" and not archived_in_year(conn, a, year)]
    # Ett återaktiverat konto får inte ta tillbaka år som ett annat lönekonto har tagit över.
    kept = conn.execute("SELECT value FROM meta WHERE key BETWEEN 'payroll-from-' AND ? ORDER BY key DESC LIMIT 1",
                        (f"payroll-from-{year:04d}",)).fetchone()
    if kept and int(kept[0]) in active:
        return int(kept[0])
    chosen = [aid for aid in active if aid in roles and roles[aid] != "extra" and int(roles[aid]) <= year]
    if chosen:
        return max(chosen, key=lambda aid: int(roles[aid]))
    return min((aid for aid in active if aid not in roles), default=None)


def internal_transfers(conn, account_id, limit):
    rows = conn.execute(
        "SELECT t.*, a.name AS other FROM account_transfers t JOIN accounts a "
        "ON a.id=CASE WHEN t.source=? THEN t.target ELSE t.source END "
        "WHERE (t.source=? OR t.target=?) AND (year,month)<=(?,?) ORDER BY t.id",
        (account_id, account_id, account_id, *limit))
    result = {}
    for r in rows:
        incoming = r["target"] == account_id
        result.setdefault((r["year"], r["month"]), []).append(dict(
            id=r["id"], label=("Från " if incoming else "Till ") + r["other"],
            delta=r["amount"] if incoming else -r["amount"]))
    return result


def goal_progress(account, ledger):
    """Jämför med senaste månadens återkommande sparplan. Ingen antagen avkastning."""
    if not account["goal"]:
        return None
    balance = ledger["actual_balance"]
    remaining = None if balance is None else max(0, account["goal"] - balance)
    latest = next((r for r in reversed(ledger["rows"]) if r["regular"] is not None), None)
    monthly = latest["regular"] if latest else 0
    months = (remaining + monthly - 1) // monthly if remaining is not None and monthly > 0 else None
    return dict(remaining=remaining, monthly=monthly, months=months, month=latest["month"] if latest else None)


def account_ledger(conn, account_id, until=None, *, calendar_year=None):
    """Månad för månad: in, avsättning/insättning, betalning, ut. Saldo None = okänt."""
    acc = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if not acc:
        return None
    acc = dict(acc)
    if calendar_year is not None:
        until = (calendar_year, 12)
    limit = until or (9999, 12)
    periods = {(r[0], r[1]) for r in conn.execute(
        "SELECT year, month FROM months WHERE (year,month)<=(?,?)", limit)}
    keys = set(periods)
    if calendar_year is not None:
        keys.update((calendar_year, m) for m in range(1, 13))
    checks = {(y, m): value for y, m, value in conn.execute(
        "SELECT year,month,balance FROM reserve_checks WHERE account_id=? AND (year,month)<=(?,?)",
        (account_id, *limit))}
    keys.update(checks)
    moves = internal_transfers(conn, account_id, limit)
    investment = acc["kind"] == "savings" and acc["purpose"] == "isk"
    values = {}
    if investment:
        for date, amount in conn.execute(
                "SELECT valued_on, amount FROM investment_values WHERE account_id=? AND valued_on<=? ORDER BY valued_on",
                (account_id, f"{limit[0]:04d}-{limit[1]:02d}-31")):
            values[tuple(map(int, date[:7].split("-")))] = (date, amount)
        keys.update(values)
    last_value_date = None
    start = opening_period(conn, "accounts", acc)
    if start and start <= limit:
        keys.add(start)
    # Behåll även rader före första kända saldo. Visa då flöden utan att gissa saldot.
    bal = actual = None if start else acc["opening"]
    as_of = None
    per = {}
    for r in conn.execute(
        "SELECT m.year, m.month, i.kind, i.budget, i.actual, i.id, i.label, i.ack, i.paid, i.method, i.due_date, i.recurring "
        "FROM items i JOIN months m ON m.id=i.month_id WHERE i.account_id=? "
        "AND (m.year,m.month)<=(?,?) ORDER BY m.year,m.month,i.id", (account_id, *limit)):
        per.setdefault((r["year"], r["month"]), []).append(dict(r))
    moved = 0
    out = []
    accounts = accounts_by_id(conn) if acc["kind"] == "bank" else {}
    primary = {}
    if accounts:
        # Lönekontot är samma konto även före första kända saldot. Saldot är då
        # okänt, men ett annat bankkonto får inte ta över löner och räkningar.
        for year in {k[0] for k in keys}:
            primary[year] = payroll_id(conn, year, accounts)
    for k in sorted(keys):
        if k == start and acc["opening"] is not None:
            bal = actual = acc["opening"]
            as_of = k if actual is not None else None
            moved = 0
        if calendar_year and k == (calendar_year, 1):
            moved = 0
        d = dict(year=k[0], month=k[1], exists=k in periods, added=0, paid=0, items=[],
                 actual_in=0, actual_out=0, opening=bal, actual_opening=actual,
                 start=k == start, check=checks.get(k), transfers=moves.get(k, []), regular=None)
        has_bookings = False
        for r in per.get(k, []):
            if r["kind"] not in ("reserve_alloc", "savings_transfer", "reserve_payment"):
                continue
            amt = eff(r)
            if r["recurring"] and r["kind"] in ("reserve_alloc", "savings_transfer"):
                d["regular"] = (d["regular"] or 0) + r["budget"]
            withdrawal = r["kind"] == "reserve_payment"
            settled = booked(r, r)
            d["paid" if withdrawal else "added"] += amt
            if settled:
                has_bookings = True
                d["actual_out" if withdrawal else "actual_in"] += amt
            d["items"].append(dict(id=r["id"], kind=r["kind"], label=r["label"], amount=amt,
                                   ack=r["ack"], booked=settled))
        if primary.get(k[0]) == account_id and k in periods:
            month, items = load_month(conn, *k)
            summary = summarize(month, items, accounts)
            plan, real = summary["cashflow"], summary["real"]
            d["added"], d["paid"] = plan["in"], plan["payroll_out"]
            d["actual_in"], d["actual_out"] = real["in"], real["payroll_out"]
            has_bookings = bool(d["actual_in"] or d["actual_out"])
        # En och samma flytt ändrar bara de två kontonas saldon, även på lönekontot.
        for move in d["transfers"]:
            has_bookings = True
            incoming = move["delta"] > 0
            d["added" if incoming else "paid"] += abs(move["delta"])
            d["actual_in" if incoming else "actual_out"] += abs(move["delta"])
        d["planned_net"] = d["added"] - d["paid"]
        d["actual_net"] = d["actual_in"] - d["actual_out"]
        moved += d["planned_net"]
        if bal is not None:
            bal += d["planned_net"]
        if not investment and actual is not None:
            actual += d["actual_net"]
        d["before_check"] = actual
        d["difference"] = checks[k] - actual if k in checks and actual is not None else None
        if k in checks:
            actual = bal = checks[k]
            moved = 0
        if has_bookings or k in checks:
            as_of = k
        if investment:
            # Insättningar är kassaflöden. De bestämmer aldrig fondens värde.
            actual = d["actual_opening"]
            bal = None
            if k in values:
                last_value_date, actual = values[k]
            d["value_date"] = last_value_date
        d.update(actual_closing=actual, closing=bal, movement_since_start=moved)
        if calendar_year is None or k[0] == calendar_year:
            out.append(d)
    return {"account": acc, "rows": out, "balance": bal, "movement": moved, "actual_balance": actual,
            "actual_as_of": last_value_date if investment else ("%04d-%02d" % as_of if as_of else None)}


def reserve_warnings(conn, year, month, items):
    """Frågor till användaren: okänt ingångssaldo eller underskott vid betalning ur reserv."""
    warns = []
    pay_accounts = {i["account_id"] for i in items if i["kind"] == "reserve_payment" and i.get("account_id")}
    for aid in pay_accounts:
        led = account_ledger(conn, aid, (year, month))
        if not led:
            continue
        row = next((r for r in led["rows"] if (r["year"], r["month"]) == (year, month)), None)
        if not row:
            continue
        acked = all(x["ack"] for x in row["items"] if x["kind"] == "reserve_payment")
        if row["closing"] is None:
            if led["account"]["budget_only"]:
                continue
            warns.append({"type": "reserve_unknown", "account_id": aid, "account": led["account"]["name"],
                          "paid": row["paid"], "acked": acked,
                          "text": f"Hur mycket hade du sparat på {led['account']['name']} vid månadens början? Du kan också följa enbart budgeten."})
        elif row["closing"] < 0:
            warns.append({"type": "reserve_shortage", "account_id": aid, "account": led["account"]["name"],
                          "shortage": -row["closing"], "acked": acked,
                          "text": f"{led['account']['name']} räcker inte: underskott {_f(row['closing'])}. "
                                  "Välj: ange ingångssaldo, täck underskottet från disponibelt eller behåll negativt."})
        elif (not led["account"]["budget_only"] and row["actual_out"] > 0
              and row["actual_closing"] is not None and row["actual_closing"] < 0):
            # Planen räcker. Att föreslå en ny insättning här kan ge dubbel avsättning.
            pending = [x for x in row["items"] if x["kind"] == "reserve_alloc"
                       and not x["booked"] and x["amount"] > 0]
            warns.append({"type": "reserve_booked_shortage", "account_id": aid,
                          "account": led["account"]["name"], "acked": acked,
                          "balance": row["actual_closing"], "pending_ids": [x["id"] for x in pending],
                          "pending": sum(x["amount"] for x in pending)})
    return warns


def debt_split(item):
    """Amortering, ränta och om fördelningen stämmer med det som har betalats.

    Utan utfall gäller planen. Uttryckligt nollutfall betyder att inget betalades.
    Vid annat belopp än fördelningen gissar vi inte vad som är ränta och amortering.
    """
    if item["actual"] == 0:
        return 0, 0, True
    amort, interest = item["amort"], item["interest"]
    if amort is None and interest is None:
        # En betalning utan uppdelning kan också komma från ett avvikande utfall i Excel.
        known = eff(item) == 0
    else:
        settled = item["paid"] or item["actual"] is not None
        known = not settled or debt_payment_amount(amort, interest) == eff(item)
    return amort or 0, interest or 0, known


def debt_ledger(conn, debt_id, until=None, *, planned=()):
    """Skuldens historik. Saldo None = okänt, till exempel efter ett utfall utan känd fördelning.

    Rader med split_mismatch har amort och interest None. Ett avläst saldo gäller alltid.
    planned är föreslagna betalningar som ännu inte är sparade.
    """
    d = conn.execute("SELECT * FROM debts WHERE id=?", (debt_id,)).fetchone()
    if not d:
        return None
    d = dict(d)
    snaps = {(r["year"], r["month"]): r["balance"] for r in conn.execute(
        "SELECT year, month, balance FROM debt_balances WHERE debt_id=?", (debt_id,))}
    pays = {}
    saved = conn.execute("SELECT mo.year, mo.month, i.amort, i.interest, i.budget, i.actual, i.paid, i.kind, i.method, i.due_date FROM items i "
                         "JOIN months mo ON mo.id=i.month_id WHERE i.debt_id=? AND i.kind='debt_payment'", (debt_id,))
    for r in [*map(dict, saved), *(p for p in planned if p["kind"] == "debt_payment" and p["debt_id"] == debt_id)]:
        p = pays.setdefault((r["year"], r["month"]), {"amort": 0, "interest": 0, "paid": 0, "mismatch": False})
        amort, interest, known = debt_split(r)
        if booked(r, r):
            p["actual_amort"] = p.get("actual_amort", 0) + amort
            p["actual_paid"] = p.get("actual_paid", 0) + eff(r)
            p["actual_mismatch"] = p.get("actual_mismatch", False) or not known
        p["amort"] += amort
        p["interest"] += interest
        p["paid"] += eff(r)
        p["mismatch"] = p["mismatch"] or not known
    start = opening_period(conn, "debts", d)
    keys = set(snaps) | set(pays)
    if start:
        keys.add(start)
    bal = actual = None if start else d["opening"]
    as_of = None
    rows = []
    for k in sorted(keys):
        if until and k > until:
            break
        if k == start:
            if d["opening"] is not None:
                bal = actual = d["opening"]
                as_of = k
            if k not in pays and k not in snaps:
                continue
        p = pays.get(k, {"amort": 0, "interest": 0, "paid": 0, "mismatch": False})
        mismatch = p["mismatch"]
        opening = bal
        if k in snaps:
            actual = bal = snaps[k]
            as_of = k
            src = "avläst"
        else:
            bal = None if bal is None or mismatch else bal - p["amort"]
            if "actual_amort" in p:
                as_of = k
                actual = None if actual is None or p["actual_mismatch"] else actual - p["actual_amort"]
            src = "beräknat"
        rows.append({"year": k[0], "month": k[1], "opening": opening,
                     "amort": None if mismatch else p["amort"], "interest": None if mismatch else p["interest"],
                     "actual_closing": actual, "actual_paid": p.get("actual_paid", 0),
                     "paid": p["paid"], "closing": bal, "source": src, "split_mismatch": mismatch})
    return {"debt": d, "rows": rows, "balance": bal, "actual_balance": actual,
            "actual_as_of": "%04d-%02d" % as_of if as_of else None}


def debt_payment_amount(amort, interest):
    return (amort or 0) + (interest or 0)


def debt_before_payment(conn, debt_id, period, planned=()):
    """Planerat saldo när månadens redan sparade betalningar är dragna. None = okänt.

    Ett saldo som är avläst i samma månad är ett slutsaldo och används därför inte.
    """
    ledger = debt_ledger(conn, debt_id, period, planned=planned)
    if not ledger:
        return None
    last = ledger["rows"][-1] if ledger["rows"] else None
    if not last or (last["year"], last["month"]) != tuple(period):
        return ledger["balance"]
    if last["opening"] is None or last["split_mismatch"]:
        return None
    return last["opening"] - last["amort"]


# ---------- Månadshantering ----------

def shift_date(datestr, months):
    if not datestr:
        return None
    try:
        d = subs.parse_date(datestr)
    except ValueError:
        return None
    return subs.add_months(d, months).isoformat()


COPY_FIELDS = ("kind", "label", "category", "budget", "pay_day", "method", "note", "recurring", "marker",
               "account_id", "debt_id", "amort", "interest", "series_key", "sort")


def copy_month(conn, src, dst):
    from . import planning
    plan = planning.preview(conn, src, dst, "recurring")
    return {**planning.apply(conn, plan), "warnings": plan["notes"]}


def sync_subscriptions(conn, year, month, *, warnings=None):
    from . import planning
    mid, _ = get_or_create_month(conn, year, month)
    _, items = load_month(conn, year, month)
    rows = [r for r in planning.charges(conn, (year, month), items, warnings=warnings)
            if not planning.charge_conflict(conn, r, items, warnings)]
    for row in rows:
        planning.insert(conn, mid, row)
    return len(rows)


# ---------- År ----------

def starts_after(row, year):
    """Lån eller konto vars ingångsmånad ligger efter året har inget saldo att visa."""
    return bool(row["opening_year"] and row["opening_month"] and row["opening_year"] > year)


METRICS = ("income_total", "bills_total", "left", "allocs_total", "disposable", "living_budget", "extra",
           "fixed_only", "loans", "autogiro_only", "savings_part", "savings_budget", "savings_actual", "reserve_payments", "card_invoices", "gross")


def archived_in_year(conn, row, year, *, debt=False):
    if not row["archived"]:
        return False
    table = "debts" if debt else "accounts"
    stamp = conn.execute("SELECT value FROM meta WHERE key=?", (f"archived-{table}-{row['id']}",)).fetchone()
    return not stamp or year >= int(stamp[0])


def visible_in_year(conn, row, year, *, debt=False):
    """Arkivering gäller från valt år. Äldre data behåller sina saldon."""
    start = opening_period(conn, "debts" if debt else "accounts", row)
    if not archived_in_year(conn, row, year, debt=debt) and (not start or start[0] <= year):
        return True
    if not debt and row["purpose"] == "isk" and conn.execute(
            "SELECT 1 FROM investment_values WHERE account_id=? AND valued_on BETWEEN ? AND ?",
            (row["id"], f"{year:04d}-01-01", f"{year:04d}-12-31")).fetchone():
        return True
    if not debt and conn.execute("SELECT 1 FROM account_transfers WHERE year=? AND ? IN (source,target) LIMIT 1",
                                 (year, row["id"])).fetchone():
        return True
    # Äldre arkiv saknar arkiveringsår. Bevara år med underlag, även före första saldo.
    column = "debt_id" if debt else "account_id"
    table = "debt_balances" if debt else "reserve_checks"
    return bool(conn.execute(
        f"SELECT 1 FROM items i JOIN months m ON m.id=i.month_id WHERE i.{column}=? AND m.year=? "
        f"UNION ALL SELECT 1 FROM {table} WHERE {column}=? AND year=? LIMIT 1",
        (row["id"], year, row["id"], year)).fetchone())


def year_summary(conn, year):
    accs = accounts_by_id(conn)
    w = weeks_per_month(conn)
    months = []
    totals = {k: 0 for k in METRICS}
    for m in range(1, 13):
        mo, items = load_month(conn, year, m)
        if not mo:
            months.append({"month": m, "exists": False})
            continue
        s = summarize(mo, items, accs, w)
        row = {"month": m, "exists": True}
        for k in METRICS:
            row[k] = s[k]
            totals[k] += s[k]
        row["bills"] = s["bills"]
        row["allocs"] = s["allocs"]
        months.append(row)
    # Äldre API-fältet tax_paid avser planen inklusive utfall.
    tax_rows = drill(conn, year, "reserve_payments")
    tax_ids = {a["id"] for a in accs.values() if a["kind"] == "reserve" and a["purpose"] == "tax"}
    tax_paid = sum(eff(i) for i in tax_rows if i["account_id"] in tax_ids and payment_class(i) == "tax")
    tax_totals = {key: sum(map(eff, drill(conn, year, key))) for key in
                  ("tax_actual", "lenses_actual", "tax_alloc", "tax_alloc_actual")}
    balances = {"debts": [], "accounts": []}
    for d in conn.execute("SELECT * FROM debts"):
        led = debt_ledger(conn, d["id"], (year, 12))
        if not visible_in_year(conn, d, year, debt=True):
            continue
        rows_y = led["rows"]
        balances["debts"].append({"id": d["id"], "name": led["debt"]["name"], "kind": led["debt"]["kind"],
                                  "balance": led["balance"], "actual_balance": led["actual_balance"],
                                  "actual_as_of": led["actual_as_of"],
                                  "as_of": f"{rows_y[-1]['year']}-{rows_y[-1]['month']:02d}" if rows_y else None})
    for a in accs.values():
        if a["kind"] == "bank" or not visible_in_year(conn, a, year) or simple_transport(conn, a, (year, 12)):
            continue
        led = account_ledger(conn, a["id"], calendar_year=year)
        balances["accounts"].append({"id": a["id"], "name": a["name"], "kind": a["kind"], "purpose": a["purpose"],
                                     "actual_balance": led["actual_balance"], "actual_as_of": led["actual_as_of"],
                                     "balance": led["balance"], "movement": led["movement"]})
    return {"year": year, "months": months, "totals": totals, "tax_paid": tax_paid, **tax_totals,
            "balances": balances}


DISPLAY_DRILL = {"fixed_only": "bill", "loans": "debt_payment", "autogiro_only": "autogiro"}
DRILL = {
    "income_total": INCOME_KINDS, "bills_total": BILL_KINDS, "savings_part": ("savings_transfer",),
    "allocs_total": (ALLOC_KIND,), "reserve_payments": ("reserve_payment",), "card_invoices": ("card_invoice",),
    **dict.fromkeys(DISPLAY_DRILL, ("bill", "debt_payment", "autogiro")),
    "fixed": BILL_GROUPS["fixed"], "subs": BILL_GROUPS["subs"], "autogiro": BILL_GROUPS["autogiro"],
}


def drill(conn, year, metric, month=None):
    if metric in ("savings_budget", "savings_actual"):
        rows = drill(conn, year, "savings_part", month)
        if metric == "savings_actual":
            return [r for r in rows if booked(r, r)]
        return [dict(r, actual=None) for r in rows]
    if metric in ("tax_actual", "lenses_actual", "tax_alloc", "tax_alloc_actual"):
        kind = "reserve_alloc" if metric.startswith("tax_alloc") else "reserve_payment"
        rows = drill(conn, year, "allocs_total" if kind == "reserve_alloc" else "reserve_payments", month)
        tax = {a["id"] for a in accounts_by_id(conn).values() if a["kind"] == "reserve" and a["purpose"] == "tax"}
        return [r for r in rows if r["account_id"] in tax
                and (metric == "tax_alloc" or booked(r, r))
                and (kind == "reserve_alloc" or payment_class(r) == metric.split("_")[0])]
    if metric in ("gross", "living_budget", "extra", "left", "disposable"):
        result = []
        for m in ([month] if month else range(1, 13)):
            mo, items = load_month(conn, year, m)
            if not mo:
                continue
            if metric == "gross":
                result.append(dict(year=year, month=m, label="Bruttolön", kind="gross", actual=None, budget=mo["gross"] or 0))
                continue
            if metric != "living_budget":
                for i in items:
                    if i["kind"] in INCOME_KINDS + BILL_KINDS or (metric != "left" and i["kind"] == ALLOC_KIND):
                        amount = eff(i) if i["kind"] in INCOME_KINDS else -eff(i)
                        result.append(dict(i, year=year, month=m, actual=amount))
            if metric in ("living_budget", "extra"):
                result.append(dict(year=year, month=m, label="Levnadsbudget", kind="", actual=None,
                                   budget=mo["living_budget"] * (-1 if metric == "extra" else 1)))
        return result
    kinds = DRILL.get(metric)
    if not kinds:
        raise ValueError("Okänt mått")
    ph = ",".join("?" * len(kinds))
    q = (f"SELECT i.*, mo.year, mo.month FROM items i JOIN months mo ON mo.id=i.month_id "
         f"WHERE mo.year=? AND i.kind IN ({ph})")
    args = [year, *kinds]
    if month:
        q += " AND mo.month=?"
        args.append(month)
    q += " ORDER BY mo.month, i.sort, i.id"
    rows = [dict(r) for r in conn.execute(q, args)]
    if metric in DISPLAY_DRILL:
        return [r for r in rows if display_kind(r) == DISPLAY_DRILL[metric]]
    return rows


# ---------- Kalkyler (egna parametrar, inga förinställda regler) ----------

PARAM_NAMES = {
    "monthly": "månadsbelopp", "deduction_per_day": "avdrag per dag",
    "other_deduction": "övriga avdrag", "days": "antal dagar", "amount": "belopp",
    "qty": "antal", "per_months": "antal månader", "share_pct": "andel i procent",
}


def _amt(params, key):
    v = params.get(key)
    try:
        return money.to_ore(v) or 0
    except money.AmountError:
        raise ValueError(f"Ogiltigt belopp för {PARAM_NAMES[key]}.")


def _num(params, key, default=0):
    v = params.get(key, default)
    if v in (None, ""):
        return default
    try:
        value = Decimal(str(v).replace(",", ".").replace(" ", ""))
    except InvalidOperation:
        raise ValueError(f"Ogiltigt tal för {PARAM_NAMES[key]}.")
    if not math.isfinite(value) or not math.isfinite(float(value)):
        raise ValueError(f"Ogiltigt tal för {PARAM_NAMES[key]}.")
    return value


def _calc_ore(num, den, label):
    """Exakta decimaltal och en enda avrundning, med samma regel som övriga belopp."""
    try:
        value = money.div_round(num, den)
    except ArithmeticError:
        value = None
    if value is None or abs(value) > 10**15:
        raise ValueError(f"Beloppet är för stort för {label}.")
    return value


def calc_preview(ctype, params):
    """Returnerar {'lines': [...], 'total': öre, 'text': formel}. Alla parametrar anges av användaren."""
    lines = []
    if ctype == "underhall":
        total = 0
        for i, p in enumerate(params.get("persons") or []):
            name = p.get("name") or f"Person {i+1}"
            base = _amt(p, "monthly")
            days = _num(p, "days")
            if days < 0:
                raise ValueError(f"Antal dagar kan inte vara negativt för {name}.")
            per_day = _amt(p, "deduction_per_day")
            other = _amt(p, "other_deduction")
            ded = _calc_ore(days * per_day, 1, name) + other
            res = base - ded
            text = f"{name}: {_f(base)} − ({float(days):g} dagar × {_f(per_day)} + {_f(other)}) = {_f(res)}"
            if params.get("floor_zero", True) and res < 0:
                res = 0
                text += f". Aldrig under 0 kr ger {_f(res)}"
            total += res
            lines.append({"label": name, "amount": res, "text": text})
        return {"lines": lines, "total": total, "text": f"Underhåll totalt = {_f(total)}"}
    if ctype in ("boende", "parkering", "fordon", "fri"):
        total = 0
        for r in params.get("rows") or []:
            amount = _amt(r, "amount")
            per = _num(r, "per_months", 1)
            if per <= 0:
                raise ValueError(f"Antal månader måste vara större än 0 för {r.get('label') or 'Rad'}.")
            qty = _num(r, "qty", 1)
            share = _num(r, "share_pct", 100)
            val = _calc_ore(amount * qty * share, per * 100, r.get("label") or "Rad")
            total += val
            lines.append({"label": r.get("label") or "Rad", "amount": val,
                          "text": f"{r.get('label') or 'Rad'}: {_f(amount)} × {float(qty):g} / {float(per):g} mån × {float(share):g} % = {_f(val)}"})
        return {"lines": lines, "total": total, "text": f"Per månad = {_f(total)}"}
    raise ValueError("Okänd kalkyltyp")


def iso_today():
    return dt.date.today().isoformat()


__all__ = ["summarize", "month_summary", "copy_month", "sync_subscriptions", "year_summary", "account_ledger",
           "debt_ledger", "drill", "calc_preview", "reserve_id"]
