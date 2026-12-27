"""Läsande jämförelse mellan betalningsscheman och månadernas registrerade rader. Skriver aldrig."""
import json

from . import calc, planning, subs

SINGLE = ("once", "lifetime")
CONTRACT_KINDS = ("bill", "autogiro", "card_sub")


def rows_by_charge(conn):
    """Rader som kan höra till ett schema, sökbara på månad och koppling eller namn."""
    found = {}
    for row in conn.execute(
            "SELECT i.*, m.year, m.month FROM items i JOIN months m ON m.id=i.month_id "
            "WHERE i.subscription_id IS NOT NULL OR i.kind IN ('bill','autogiro','card_sub') "
            "ORDER BY i.sort, i.id"):
        row = dict(row)
        # En rad som hör till ett annat schema får aldrig räknas hit via namnet.
        key = row["subscription_id"]
        if key is None:
            if row["kind"] not in CONTRACT_KINDS or calc.idle_subscription(row):
                continue
            key = planning.contract_name(row["label"])
        found.setdefault((row["year"], row["month"], key), []).append(row)
    return found


def rows_for(found, sub, date):
    """Månadens rader för en debitering. Den kopplade raden går före en egen rad med samma namn."""
    return (found.get((date.year, date.month, sub["id"]))
            or found.get((date.year, date.month, planning.contract_name(sub["name"]))) or [])


def quote(conn, prices, date):
    """Schemats belopp enligt pris och kurs för datumet. sek är None när pris eller kurs saknas."""
    price = subs.price_at(prices, date)
    result = dict(amount=None, currency=None, sek=None, rate_micro=None, rate_date=None, rate_source="saknas",
                  price_missing=not price)
    if not price:
        return result
    result.update(amount=price["amount"], currency=price["currency"])
    try:
        rate, rate_id, source = subs.rate_for(conn, price["currency"], date)
    except ValueError:
        return result
    result.update(sek=subs.convert(price["amount"], rate), rate_source=source)
    if price["currency"] != "SEK":
        saved = rate_id and conn.execute("SELECT date FROM fx_rates WHERE id=?", (rate_id,)).fetchone()
        result.update(rate_micro=rate, rate_date=saved["date"] if saved else None)
    return result


def _saved_quote(value, amount):
    try:
        fx = json.loads(value or "null")
        if fx and subs.convert(fx["amount"], fx["rate_micro"]) == amount:
            return dict(amount=fx["amount"], currency=fx["currency"], rate_micro=fx["rate_micro"],
                        rate_date=fx.get("date"), rate_source=fx.get("source"))
    except (KeyError, TypeError, ValueError):
        pass
    return None


def saved_rate(conn, row):
    """Kursen bakom radens belopp. None när beloppet är eget och inte längre följer någon kurs."""
    amount = calc.eff(row)
    if row["actual"] is not None:
        fx = _saved_quote(row["actual_fx"], amount)
        if fx or amount != row["budget"]:
            return fx
    fx = _saved_quote(row["budget_fx"], amount)
    if fx:
        return fx
    if not row["fx_rate_id"] or row["orig_amount"] is None or row["orig_currency"] in (None, "SEK"):
        return None
    rate = conn.execute("SELECT rate_micro, date, source FROM fx_rates WHERE id=? AND currency=?",
                        (row["fx_rate_id"], row["orig_currency"])).fetchone()
    if rate and subs.convert(row["orig_amount"], rate["rate_micro"]) == amount:
        return dict(amount=row["orig_amount"], currency=row["orig_currency"], rate_micro=rate["rate_micro"],
                    rate_date=rate["date"], rate_source=rate["source"])
    return None


def registered(conn, rows, sek):
    """Månadens sparade belopp bredvid schemats. Raden lämnas alltid orörd."""
    if not rows:
        return None
    total = sum(map(calc.eff, rows))
    return dict(year=rows[0]["year"], month=rows[0]["month"], label=rows[0]["label"], kind=rows[0]["kind"],
                sek=total, booked=all(calc.booked(r, r) for r in rows), differs=sek != total,
                difference=None if sek is None else total - sek,
                fx=saved_rate(conn, rows[0]) if len(rows) == 1 else None)


def state(sub, first, last, rows):
    """Schemats läge i perioden [first, last].

    Engång och livstid har bara sin enda debitering. Därefter är de slutförda och räknas inte som pågående.
    """
    if sub["start_date"] > last.isoformat():
        return "future"
    if sub["end_date"] and sub["end_date"] < first.isoformat():
        return "ended"
    if sub["cycle"] not in SINGLE:
        return "cancelled" if sub["cancelled_on"] else "active"
    # Samma betalstatus som i Månad. Kreditköp och nollbelopp har ingen egen utbetalning att vänta på.
    if any(calc.payment_state(r, calc.debit_status(r, r)) in ("unpaid", "pending") for r in rows):
        return "unpaid"
    if sub["start_date"] >= first.isoformat() and not (rows and all(calc.booked(r, r) for r in rows)):
        return "due"
    return "license" if sub["cycle"] == "lifetime" else "completed"
