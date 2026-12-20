"""Säker utvärdering av enkla Excel-formler (aldrig eval/exec).

Stöd: tal, cellreferenser (A1, $A$1, Blad!A1, 'Blad 1'!A1), områden i SUM/SUMMA/MIN/MAX/AVERAGE/MEDEL,
+ - * / , unära tecken och parenteser. Allt annat ger FormulaError.
"""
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
FUNCS = {"SUM": sum, "SUMMA": sum, "MIN": min, "MAX": max,
         "AVERAGE": lambda v: sum(v) / len(v) if v else 0, "MEDEL": lambda v: sum(v) / len(v) if v else 0}


class FormulaError(ValueError):
    pass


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
        key = (sheet, c, r)
        if key in self.cache:
            return self.cache[key]
        if key in self.stack:
            raise FormulaError("Cirkelreferens")
        v = self.get_cell(sheet, c, r)
        if isinstance(v, str) and v.startswith("="):
            self.stack.add(key)
            try:
                v = self.evaluate(v, sheet)
            finally:
                self.stack.discard(key)
        self.cache[key] = v
        return v

    def evaluate(self, formula, sheet):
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
            v = v + r if op == "+" else v - r
        return v

    def _term(self):
        v = self._unary()
        while self._peek() in (("op", "*"), ("op", "/")):
            op = self._next()[1]
            r = self._unary()
            if op == "*":
                v = v * r
            else:
                if r == 0:
                    raise FormulaError("Division med noll")
                v = v / r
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
            return 0
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, (int, float)):
            return v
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
            return self.cell_value(sheet, c, r)
        finally:
            self.toks, self.i, self.sheet = st

    def _atom(self):
        kind, val = self._next()
        if kind == "num":
            return float(val) if "." in val else int(val)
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
                    k, v = self._peek()
                    if k == "ref" and ":" in v:
                        self._next()
                        args.extend(x for x in self._values_in(v) if isinstance(x, (int, float)) and not isinstance(x, bool))
                    else:
                        args.append(self._expr())
                    if self._peek() in (("op", ","), ("op", ";")):
                        self._next()
                        continue
                    break
            if self._next() != ("op", ")"):
                raise FormulaError("Saknar )")
            return FUNCS[name](args) if args or name in ("SUM", "SUMMA") else 0
        if (kind, val) == ("op", "("):
            v = self._expr()
            if self._next() != ("op", ")"):
                raise FormulaError("Saknar )")
            return v
        raise FormulaError("Ogiltig formel")
