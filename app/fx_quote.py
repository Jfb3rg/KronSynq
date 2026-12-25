"""Valutaoffert: omräkning av ett utländskt belopp till SEK utan att skriva till databasen.

Gränssnitt:
    quote(conn, currency, amount, fetch, today=None) -> dict
        currency  "EUR", "USD" eller "GBP" (skiftläge ignoreras)
        amount    heltal i utländska ören (> 0)
        fetch     fetch(url) -> dict, anropas bara med en fast adress utan användardata
        today     datetime.date (standard: dagens datum)
    Returnerar {"sek", "currency", "amount", "rate_micro", "date", "source", "warning"}.
        source    "live"   = hämtad nu (eller ur dagens korta cache)
                  "lokal"  = senaste lokala kurs i fx_rates (datum <= today)
                  "reserv" = manuell reservkurs från inställningarna (date = None)
    ValueError med svensk text vid ogiltig indata eller när ingen kurs alls finns.

Funktionen läser bara: den sparar aldrig kurser eller offerter. Bekräftad offert sparas av anroparen.
"""
import datetime as dt
import threading
import time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from . import db, money

CURRENCIES = ("EUR", "USD", "GBP")
DEFAULT_URL = "https://api.frankfurter.dev/v1/latest?base=SEK&symbols=EUR,USD,GBP"
MAX_AMOUNT = 10 ** 12          # 10 miljarder i utländsk valuta
MIN_RATE, MAX_RATE = 1, 10 ** 10  # rate_micro, SEK per enhet * 1 000 000
CACHE_SECONDS = 15 * 60
STALE_DAYS = 4                 # helg och helgdagar ger normalt några dagar gammal kurs

_cache = {}
_cache_lock = threading.Lock()
_clock = time.monotonic


class PayloadError(ValueError):
    """Ogiltigt kurssvar (svensk text, säker att visa)."""


def clear_cache():
    with _cache_lock:
        _cache.clear()


# ---------- Validering ----------

def _check_input(currency, amount, today):
    if not isinstance(currency, str) or currency.strip().upper() not in CURRENCIES:
        raise ValueError("Valutan måste vara EUR, USD eller GBP.")
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise ValueError("Beloppet måste anges som heltal i ören.")
    if amount <= 0:
        raise ValueError("Beloppet måste vara större än noll.")
    if amount > MAX_AMOUNT:
        raise ValueError("Beloppet är orimligt stort.")
    if today is None:
        today = dt.date.today()
    elif isinstance(today, dt.datetime):
        today = today.date()
    elif not isinstance(today, dt.date):
        raise ValueError("Ogiltigt datum.")
    return currency.strip().upper(), today


def _to_decimal(v):
    if isinstance(v, bool) or not isinstance(v, (int, float, Decimal, str)):
        return None
    try:
        d = Decimal(str(v).strip())
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite() or d <= 0:
        return None
    return d


def _micro(d):
    q = int(d.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return q if MIN_RATE <= q <= MAX_RATE else None


def parse_payload(payload, today):
    """Tolka kurssvar exakt med Decimal. Returnerar (datum eller None, {valuta: rate_micro}).

    base=SEK (Frankfurter): värdet är utländsk valuta per 1 SEK och inverteras.
    Utan base: värdet är SEK per 1 enhet utländsk valuta. Annan bas avvisas.
    Används både vid direktinmatning och av Hämta automatiskt. today=None hoppar över framtidskontrollen."""
    if not isinstance(payload, dict):
        raise PayloadError("Ogiltigt svar från kurstjänsten.")
    base = payload.get("base")
    if base not in (None, "", "SEK"):
        raise PayloadError("Kurstjänsten svarade med fel basvaluta.")
    rates = payload.get("rates")
    if not isinstance(rates, dict):
        raise PayloadError("Kurser saknas i svaret.")
    raw_date = payload.get("date")
    date = None
    if raw_date not in (None, ""):
        try:
            date = dt.date.fromisoformat(str(raw_date))
        except ValueError:
            raise PayloadError("Ogiltigt kursdatum i svaret.") from None
        if today is not None and date > today:
            raise PayloadError("Kursdatumet ligger i framtiden.")
    out = {}
    for c in CURRENCIES:
        d = _to_decimal(rates.get(c))
        if d is None:
            continue
        m = _micro(Decimal(1_000_000) / d if base == "SEK" else d * 1_000_000)
        if m is not None:
            out[c] = m
    return date, out


# ---------- Källor ----------

def _source_url(conn):
    """Fast standardadress. Anpassad adress läses bara när automatisk uppdatering är på."""
    if db.get_setting(conn, "fx_auto_enabled", "0") == "1":
        url = (db.get_setting(conn, "fx_auto_url", "") or "").strip()
        if url.startswith("https://"):
            return url
    return DEFAULT_URL


def _fetch_rates(url, fetch, today):
    key = (url, today.isoformat())
    now = _clock()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1], hit[2]
    payload = fetch(url)
    date, rates = parse_payload(payload, today)
    if rates:
        with _cache_lock:
            for k in [k for k in _cache if k[1] != key[1]]:
                del _cache[k]
            _cache[key] = (now, date, rates)
    return date, rates


def _local_rate(conn, currency, today):
    """Senaste lokala daterade kurs. Låsta reservkurser gäller bara sitt eget datum (som subs.rate_for)."""
    r = conn.execute("SELECT date, rate_micro FROM fx_rates WHERE currency=? AND date<=? "
                     "AND (source!='reserv' OR date=?) ORDER BY date DESC LIMIT 1",
                     (currency, today.isoformat(), today.isoformat())).fetchone()
    if not r or not (MIN_RATE <= int(r["rate_micro"]) <= MAX_RATE):
        return None
    return int(r["rate_micro"]), r["date"]


def _fallback_rate(conn, currency):
    v = db.get_setting(conn, f"fx_fallback_{currency}", "")
    try:
        m = int(str(v).strip())
    except (TypeError, ValueError):
        return None
    return m if MIN_RATE <= m <= MAX_RATE else None


def _result(currency, amount, rate, date, source, warning):
    return {"sek": money.div_round(amount * rate, 1_000_000), "currency": currency, "amount": amount,
            "rate_micro": rate, "date": date, "source": source, "warning": warning}


# ---------- Offert ----------

def quote(conn, currency, amount, fetch, today=None):
    currency, today = _check_input(currency, amount, today)
    reason = ""
    if db.get_setting(conn, "fx_input_enabled", "1") == "0":
        reason = "Kurshämtning är avstängd."
    elif not callable(fetch):
        reason = "Kurshämtning är inte tillgänglig."
    else:
        try:
            date, rates = _fetch_rates(_source_url(conn), fetch, today)
        except Exception as e:  # nätverk, tolkning eller ogiltigt svar
            reason = "Kunde inte hämta dagens kurs" + (f" ({str(e).rstrip('.')})." if isinstance(e, PayloadError) else ".")
        else:
            if currency in rates:
                warning = ""
                if date is None:
                    warning = "Kurstjänsten angav inget kursdatum. Kontrollera kursen."
                elif (today - date).days > STALE_DAYS:
                    warning = f"Senaste publicerade kurs är från {date.isoformat()}."
                return _result(currency, amount, rates[currency], date.isoformat() if date else None,
                               "live", warning)
            reason = f"Kurstjänsten saknar kurs för {currency}."

    local = _local_rate(conn, currency, today)
    if local:
        rate, date = local
        warning = f"{reason} Senaste lokala kurs från {date} används."
        if reason == "Kurshämtning är avstängd." and date == today.isoformat():
            warning = ""
        return _result(currency, amount, rate, date, "lokal", warning)
    fb = _fallback_rate(conn, currency)
    if fb:
        return _result(currency, amount, fb, None, "reserv",
                       f"{reason} Ingen daterad kurs finns – manuell reservkurs används. "
                       "Kontrollera beloppet innan du bekräftar.")
    raise ValueError(f"Kurs saknas för {currency}. Ange en daterad kurs eller reservkurs.")
