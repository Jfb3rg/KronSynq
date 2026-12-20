"""Belopp i ören: tolkning och svensk formatering."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

MINUS = "−"
_SPACES = re.compile(r"[\s   ']")


class AmountError(ValueError):
    pass


def to_ore(value):
    """Tolka ett belopp i kronor (str/int/float/Decimal) till heltal ören.

    Accepterar svensk form ("1 234,50", "−500 kr") och punkt som decimal.
    None/"" ger None.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise AmountError("Ogiltigt belopp")
    if isinstance(value, int):
        return value * 100
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise AmountError("Ogiltigt belopp")
        d = Decimal(repr(value))
    elif isinstance(value, Decimal):
        d = value
    else:
        s = str(value).strip()
        if not s:
            return None
        s = s.replace(MINUS, "-").replace("–", "-")
        s = re.sub(r"(?i)(kr|sek|:-)$", "", s).strip()
        s = _SPACES.sub("", s)
        neg = False
        if s.startswith("(") and s.endswith(")"):
            neg, s = True, s[1:-1]
        if s.startswith("-"):
            neg, s = (not neg), s[1:]
        elif s.startswith("+"):
            s = s[1:]
        if "," in s and "." in s:
            if s.rfind(",") > s.rfind("."):
                s = s.replace(".", "").replace(",", ".")
            else:
                s = s.replace(",", "")
        elif "," in s:
            if s.count(",") > 1:
                raise AmountError(f"Ogiltigt belopp: {value!r}")
            s = s.replace(",", ".")
        elif s.count(".") > 1 or re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            s = s.replace(".", "")
        if not re.fullmatch(r"\d+(\.\d*)?|\.\d+", s):
            raise AmountError(f"Ogiltigt belopp: {value!r}")
        d = Decimal(s)
        if neg:
            d = -d
    try:
        ore = (d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except InvalidOperation as e:
        raise AmountError("Ogiltigt belopp") from e
    if abs(ore) > 10**15:
        raise AmountError("Beloppet är för stort")
    return int(ore)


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
