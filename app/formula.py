"""Säker utvärdering av enkla Excel-formler (aldrig eval/exec).

Stöd: tal, cellreferenser (A1, $A$1, Blad!A1, 'Blad 1'!A1), områden i SUM/SUMMA/MIN/MAX/AVERAGE/MEDEL,
+ - * / , unära tecken och parenteser. Allt annat ger FormulaError.

Beräkningen sker exakt, med bråktal, så att ett halvt öre avrundas rätt. Resultatet är ett heltal eller en Decimal.
"""
from decimal import Decimal, localcontext
from fractions import Fraction
import re

TOKEN = re.compile(r"""
 \s*(?:
  (?P<num>\d+(?:\.\d+)?)|
  (?P<ref>(?:(?:'(?:[^']|'')+'|[A-Za-zÅÄÖåäö0-9_.]+)!)?\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?)|
  (?P<func>[A-Za-zÅÄÖåäö.]+)\(|
  (?P<op>[-+*/(),;])
 )""", re.X)
REF_RE = re.compile(r"^(?:(?P<sheet>'(?:[^']|'')+'|[^!]+)!)?\$?(?P<c1>[A-Za-z]{1,3})\$?(?P<r1>\d+)"
                    r"(?::\$?(?P<c2>[A-Za-z]{1,3})\$?(?P<r2>\d+))?$")
CELL_ERRORS = ("#DIV/0!", "#N/A", "#NAME?", "#NULL!", "#NUM!", "#REF!", "#VALUE!")
MAX_BITS = 4096  # täljare och nämnare. Upprepade multiplikationer får inte låsa programmet.


class FormulaError(ValueError):
    pass


def _total(values):
    out = Fraction(0)
    for v in values:
        out = _checked(out + v)
    return out


def _average(values):
    if not values:
        raise FormulaError("Medelvärdet saknar tal")
    return _total(values) / len(values)


# Som i Excel är summa, minsta och största värde 0 när alla celler är tomma, medan medelvärdet saknar resultat.
FUNCS = {"SUM": _total, "SUMMA": _total, "MIN": lambda v: min(v, default=0), "MAX": lambda v: max(v, default=0),
         "AVERAGE": _average, "MEDEL": _average}


def _exact(value):
    """Ett tal som bråk. Flyttal läses med det decimalvärde som visas, 0.1 är alltså exakt en tiondel."""
    if isinstance(value, float):
        value = Decimal(repr(value))
    if isinstance(value, Decimal) and not value.is_finite():
        raise FormulaError("Ogiltigt tal")
    return _checked(Fraction(value))


def _checked(value):
    top, bottom = value.numerator.bit_length(), value.denominator.bit_length()
    if max(top, bottom) > MAX_BITS or top - bottom > 1020:  # ett flyttal rymmer högst cirka 1023 bitar
        raise FormulaError("Talet är för stort eller har för många decimaler")
    return value


def _public(value):
    """Bråk används bara internt. Utåt lämnas int eller Decimal."""
    if not isinstance(value, Fraction):
        return value
    if value.denominator == 1:
        return value.numerator
    with localcontext(prec=60):
        return Decimal(value.numerator) / Decimal(value.denominator)


def plain(value):
    """Resultatet som int eller float, för JSON och Excel-celler. Andra värden lämnas orörda."""
    return float(value) if isinstance(value, Decimal) else value


def col_to_num(c):
    n = 0
    for ch in c.upper():
        n = n * 26 + ord(ch) - 64
    return n


def num_to_col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def parse_ref(ref, default_sheet):
    m = REF_RE.match(ref)
    if not m:
        raise FormulaError(f"Ogiltig referens {ref}")
    sheet = m.group("sheet")
    if sheet:
        sheet = sheet[1:-1].replace("''", "'") if sheet.startswith("'") else sheet
    else:
        sheet = default_sheet
    c1, r1 = col_to_num(m.group("c1")), int(m.group("r1"))
    c2 = col_to_num(m.group("c2")) if m.group("c2") else c1
    r2 = int(m.group("r2")) if m.group("r2") else r1
    return sheet, min(c1, c2), min(r1, r2), max(c1, c2), max(r1, r2)


def tokenize(src):
    pos, out = 0, []
    src = src.strip()
    if src.startswith("="):
        src = src[1:]
    while pos < len(src):
        if src[pos].isspace():
            pos += 1
            continue
        m = TOKEN.match(src, pos)
        if not m or m.end() == pos:
            raise FormulaError(f"Kan inte tolka formeln vid '{src[pos:pos+10]}'")
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
        pos = m.end()
    return out


def references(formula, default_sheet):
    """Alla (blad, c1, r1, c2, r2) som formeln refererar till."""
    try:
        return [parse_ref(v, default_sheet) for k, v in tokenize(formula) if k == "ref"]
    except FormulaError:
        return []


class Evaluator:
    """get_cell(sheet, col, row) -> värde (tal, str, None eller formelsträng som börjar med '=')."""

    def __init__(self, get_cell):
        self.get_cell = get_cell
        self.cache = {}
        self.stack = set()

    def cell_value(self, sheet, c, r):
        """Cellens värde. En formel ger int eller Decimal."""
        return _public(self._cell(sheet, c, r))

    def evaluate(self, formula, sheet):
        return _public(self._evaluate(formula, sheet))

    def _cell(self, sheet, c, r):
        key = (sheet, c, r)
        if key in self.cache:
            return self.cache[key]
        if key in self.stack:
            raise FormulaError("Cirkelreferens")
        v = self.get_cell(sheet, c, r)
        if isinstance(v, str) and v.startswith("="):
            self.stack.add(key)
            try:
                v = self._evaluate(v, sheet)
            finally:
                self.stack.discard(key)
        self.cache[key] = v
        return v

    def _evaluate(self, formula, sheet):
        toks = tokenize(formula)
        self.toks, self.i, self.sheet = toks, 0, sheet
        saved = (toks, sheet)
        val = self._expr()
        self.toks, self.sheet = saved
        if self.i != len(toks):
            raise FormulaError("Oväntat slut på formeln")
        return val

    # rekursiv nedstigning (sparar tillstånd vid nästlade cellutvärderingar)
    def _peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def _next(self):
        t = self._peek()
        self.i += 1
        return t

    def _expr(self):
        v = self._term()
        while self._peek() in (("op", "+"), ("op", "-")):
            op = self._next()[1]
            r = self._term()
            v = _checked(v + r if op == "+" else v - r)
        return v

    def _term(self):
        v = self._unary()
        while self._peek() in (("op", "*"), ("op", "/")):
            op = self._next()[1]
            r = self._unary()
            if op == "/" and r == 0:
                raise FormulaError("Division med noll")
            v = _checked(v * r if op == "*" else v / r)
        return v

    def _unary(self):
        if self._peek() == ("op", "-"):
            self._next()
            return -self._unary()
        if self._peek() == ("op", "+"):
            self._next()
            return self._unary()
        return self._atom()

    def _num(self, v):
        if v is None or v == "":
            return Fraction(0)
        if isinstance(v, (int, float, Decimal, Fraction)):  # sant och falskt räknas som 1 och 0
            return _exact(v)
        raise FormulaError(f"Text i beräkning: {v!r}")

    def _values_in(self, ref):
        sheet, c1, r1, c2, r2 = parse_ref(ref, self.sheet)
        if (c2 - c1 + 1) * (r2 - r1 + 1) > 20000:
            raise FormulaError("För stort område")
        out = []
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                out.append(self._sub(sheet, c, r))
        return out

    def _sub(self, sheet, c, r):
        st = (self.toks, self.i, self.sheet)
        try:
            return self._cell(sheet, c, r)
        finally:
            self.toks, self.i, self.sheet = st

    def _reference(self):
        """Argument som bara är en cell eller ett område, även inom parentes. Ett uttryck som A1+0 är ingen referens."""
        depth = 0
        while self.toks[self.i + depth:self.i + depth + 1] == [("op", "(")]:
            depth += 1
        end = self.i + 2 * depth + 1
        inner = self.toks[self.i + depth:end]
        if (len(inner) != depth + 1 or inner[0][0] != "ref" or any(t != ("op", ")") for t in inner[1:])
                or self.toks[end:end + 1] not in ([("op", ",")], [("op", ";")], [("op", ")")])):
            return None
        self.i = end
        return inner[0][1]

    def _numbers(self, ref):
        """Talen i en referens. Tomma celler, text och sant/falskt räknas inte, precis som i Excel."""
        out = []
        for v in self._values_in(ref):
            if isinstance(v, str) and v.strip().upper() in CELL_ERRORS:
                raise FormulaError(f"En cell i {ref} innehåller felet {v.strip()}")
            if isinstance(v, (int, float, Decimal, Fraction)) and not isinstance(v, bool):
                out.append(_exact(v))
        return out

    def _atom(self):
        kind, val = self._next()
        if kind == "num":
            if len(val) > 400:
                raise FormulaError("Talet är för stort eller har för många decimaler")
            return _exact(Decimal(val))
        if kind == "ref":
            if ":" in val:
                raise FormulaError("Område utanför funktion")
            sheet, c, r, _, _ = parse_ref(val, self.sheet)
            return self._num(self._sub(sheet, c, r))
        if kind == "func":
            name = val.upper()
            if name not in FUNCS:
                raise FormulaError(f"Funktionen {val} stöds inte")
            args = []
            if self._peek() != ("op", ")"):
                while True:
                    ref = self._reference()
                    if ref:
                        args.extend(self._numbers(ref))
                    else:
                        args.append(self._expr())
                    if self._peek() in (("op", ","), ("op", ";")):
                        self._next()
                        continue
                    break
            if self._next() != ("op", ")"):
                raise FormulaError("Saknar )")
            return _checked(Fraction(FUNCS[name](args)))
        if (kind, val) == ("op", "("):
            v = self._expr()
            if self._next() != ("op", ")"):
                raise FormulaError("Saknar )")
            return v
        raise FormulaError("Ogiltig formel")
