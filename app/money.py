"""Belopp i ören: tolkning och svensk formatering."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

MINUS = "−"
MAX_ORE = 10**15
# Tillåtna skrivsätt. Tusental ska stå i grupper om tre siffror med samma tecken hela vägen och talet får ha högst
# ett decimaltecken. Samma regler finns i parseKr i static/core.js.
_HEAD = r"[1-9][0-9]{0,2}"
_FORMS = [re.compile(p) for p in (
    rf"({_HEAD}(?:\.[0-9]{{3}})+)(?:,([0-9]*))?",  # 1.234 och 1.234,56
    rf"({_HEAD}(?:,[0-9]{{3}})+)\.([0-9]*)",  # 1,234.56
    rf"({_HEAD}(?:,[0-9]{{3}}){{2,}})",  # 1,234,567. En ensam grupp, 1,234, är ett svenskt decimaltal.
    rf"({_HEAD}(?:\s+[0-9]{{3}})+|{_HEAD}(?:['’][0-9]{{3}})+|[0-9]*)(?:[.,]([0-9]*))?",  # 1 234,56 och 1234.56
)]


class AmountError(ValueError):
    pass


def _parse(text):
    """Texten som Decimal kronor. Felskrivna tal avvisas i stället för att tolkas om."""
    s = text.replace(MINUS, "-").replace("–", "-")
    s = re.sub(r"(?i)(kr|sek|:-)$", "", s).strip()
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1].strip()
    elif s[:1] in ("-", "+"):
        neg, s = s[0] == "-", s[1:].strip()
    for form in _FORMS:
        match = form.fullmatch(s)
        if match:
            break
    else:
        raise AmountError(f"Ogiltigt belopp: {text!r}")
    whole = re.sub(r"[^0-9]", "", match[1])
    part = match[2] if form.groups == 2 else None
    if not whole and not part:
        raise AmountError(f"Ogiltigt belopp: {text!r}")
    d = Decimal(f"{whole or 0}.{part or 0}")
    return d.copy_negate() if neg else d  # -d skulle avrunda långa tal


def to_ore(value):
    """Tolka ett belopp i kronor (str/int/float/Decimal) till heltal ören.

    Accepterar svensk form ("1 234,50", "1.234,50", "−500 kr") och engelsk form ("1,234.50"). None/"" ger None.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise AmountError("Ogiltigt belopp")
    if isinstance(value, (int, Decimal)):
        d = Decimal(value)
    elif isinstance(value, float):
        d = Decimal(repr(value))
    else:
        s = str(value).strip()
        if not s:
            return None
        d = _parse(s)
    if not d.is_finite():
        raise AmountError("Ogiltigt belopp")
    if abs(d) > MAX_ORE:  # före avrundningen, som har begränsad precision
        raise AmountError("Beloppet är för stort")
    try:
        # Avrunda i ett enda steg. En multiplikation med 100 kan avrunda talet en gång för mycket.
        ore = int(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP).scaleb(2))
    except InvalidOperation as e:
        raise AmountError("Ogiltigt belopp") from e
    if abs(ore) > MAX_ORE:
        raise AmountError("Beloppet är för stort")
    return ore


def fmt(ore, unit=True):
    """Formatera ören som svensk text: 1 234,50 kr, underskott med minustecken."""
    if ore is None:
        return "okänt"
    sign = MINUS if ore < 0 else ""
    o = abs(int(ore))
    kr, rest = divmod(o, 100)
    s = f"{kr:,}".replace(",", " ")
    s = f"{sign}{s},{rest:02d}"
    return s + (" kr" if unit else "")


def to_kr(ore):
    """Ören till Decimal kronor (för export)."""
    if ore is None:
        return None
    return Decimal(int(ore)) / 100


def div_round(num, den):
    """Heltalsdivision med avrundning half-up (även negativa tal)."""
    if den == 0:
        raise ZeroDivisionError
    q = (Decimal(num) / Decimal(den)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(q)
