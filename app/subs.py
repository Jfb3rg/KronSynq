"""Abonnemang: debiteringsschema, jämförbar månadskostnad och valutakurser."""
import calendar
import datetime as dt

from . import money

CYCLE_MONTHS = {"month": 1, "quarter": 3, "halfyear": 6, "year": 12}
CYCLES = ("month", "quarter", "halfyear", "year", "once", "lifetime")
CYCLE_LABEL = {"month": "Månad", "quarter": "Kvartal", "halfyear": "Halvår", "year": "År", "once": "Engång", "lifetime": "Livstid"}
CURRENCIES = ("SEK", "EUR", "USD", "GBP")


def parse_date(s):
    if isinstance(s, dt.date):
        return s
    return dt.date.fromisoformat(str(s)[:10])


def add_months(d, n, anchor_day=None):
    """Lägg till n månader; dagen kläms till månadens sista (31 jan → 28/29 feb → 31 mar)."""
    anchor = anchor_day or d.day
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    last = calendar.monthrange(y, m)[1]
    return dt.date(y, m, min(anchor, last))


def month_bounds(year, month):
    return dt.date(year, month, 1), dt.date(year, month, calendar.monthrange(year, month)[1])


def charge_dates(sub, start, end):
    """Alla debiteringsdatum för abonnemanget i [start, end].

    Engång och livstid debiteras exakt en gång (startdatum) och förnyas aldrig.
    Uppsagda abonnemang debiteras inte efter end_date (sista giltighetsdag).
    """
    first = parse_date(sub["start_date"])
    stop = parse_date(sub["end_date"]) if sub.get("end_date") else None
    cycle = sub["cycle"]
    out = []
    if cycle in ("once", "lifetime"):
        if start <= first <= end and (stop is None or first <= stop):
            out.append(first)
        return out
    step = CYCLE_MONTHS[cycle]
    k = 0
    if first < start:  # hoppa fram utan att loopa genom århundraden
        months_between = (start.year - first.year) * 12 + (start.month - first.month)
        k = max(0, months_between // step - 1)
    while True:
        d = add_months(first, k * step, first.day)
        if d > end or (stop and d > stop):
            break
        if d >= start:
            out.append(d)
        k += 1
        if k > 100000:
            break
    return out


def price_at(prices, date):
    """Pris som gäller på datum (senaste valid_from <= datum). prices: list av dict."""
    best = None
    for p in prices:
        if parse_date(p["valid_from"]) <= date and (best is None or p["valid_from"] > best["valid_from"]):
            best = p
    if best is None and prices:
        best = min(prices, key=lambda p: p["valid_from"])
    return best


def comparable_monthly(cycle, amount):
    """Jämförbar månadskostnad i samma valuta (minor units). Engång/livstid: 0."""
    if cycle in ("once", "lifetime"):
        return 0
    return money.div_round(amount, CYCLE_MONTHS[cycle])


def next_charge(sub, today):
    if sub.get("cancelled_on") and sub.get("end_date") and parse_date(sub["end_date"]) < today:
        return None
    ds = charge_dates(sub, today, add_months(today, 25))
    return ds[0] if ds else None


def cancel_deadline(sub, today):
    """Nästa dag, från och med today, då en uppsägning hinner före en förnyelse.

    Om fristen för närmaste förnyelse har passerat gäller den första förnyelse som går att hinna med.
    """
    if sub["cycle"] in ("once", "lifetime") or sub.get("cancelled_on"):
        return None
    notice = dt.timedelta(days=int(sub.get("notice_days") or 0))
    earliest = today + notice
    renewals = charge_dates(sub, earliest, add_months(earliest, 25))
    return renewals[0] - notice if renewals else None


# ---------- Valuta ----------

def rate_for(conn, currency, date):
    """Returnerar (rate_micro, fx_rate_id eller None, källa). SEK = 1."""
    if currency == "SEK":
        return 1_000_000, None, "SEK"
    r = conn.execute("SELECT id, rate_micro, source FROM fx_rates WHERE currency=? AND date<=? "
                     "AND (source!='reserv' OR date=?) ORDER BY date DESC LIMIT 1",
                     (currency, date.isoformat(), date.isoformat())).fetchone()
    if r:
        return r["rate_micro"], r["id"], r["source"]
    fb = conn.execute("SELECT value FROM settings WHERE key=?", (f"fx_fallback_{currency}",)).fetchone()
    if fb and fb["value"]:
        return int(fb["value"]), None, "reserv"
    raise ValueError(f"Kurs saknas för {currency}")


def convert(amount_minor, rate_micro):
    return money.div_round(amount_minor * rate_micro, 1_000_000)


def lock_rate_used(conn, currency, date, rate_micro, rate_id):
    """Lås kursen som användes för en historisk debitering. Reservkurs sparas som låst daterad kurs."""
    if currency == "SEK":
        return None
    if rate_id:
        conn.execute("UPDATE fx_rates SET locked=1 WHERE id=?", (rate_id,))
        return rate_id
    cur = conn.execute("INSERT OR IGNORE INTO fx_rates(currency, date, rate_micro, source, locked) "
                       "VALUES(?,?,?,'reserv',1)", (currency, date.isoformat(), rate_micro))
    if cur.lastrowid and cur.rowcount:
        return cur.lastrowid
    r = conn.execute("SELECT id FROM fx_rates WHERE currency=? AND date=?", (currency, date.isoformat())).fetchone()
    conn.execute("UPDATE fx_rates SET locked=1 WHERE id=?", (r["id"],))
    return r["id"]


def parse_auto_rates(payload):
    """Tolka svar från en kurs-tjänst i formatet {"date": "...", "rates": {"EUR": 11.5, ...}} (SEK per enhet)
    eller Frankfurter-format med base=SEK ({"base":"SEK","rates":{"EUR":0.087}}).
    Returnerar (datum, {valuta: rate_micro}). Annan angiven bas ger ValueError."""
    base = payload.get("base")
    if base not in (None, "", "SEK"):
        raise ValueError("Kurstjänsten använder en annan basvaluta än SEK. Inga kurser sparades.")
    rates = payload.get("rates") or {}
    out = {}
    for c in ("EUR", "USD", "GBP"):
        v = rates.get(c)
        if not isinstance(v, (int, float)) or v <= 0:
            continue
        sek_per = (1 / v) if base == "SEK" else v
        out[c] = int(round(sek_per * 1_000_000))
    return payload.get("date"), out
