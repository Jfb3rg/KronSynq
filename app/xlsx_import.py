"""Lokal Excel-import med förhandsgranskning, cellreferenser, flaggor, dubblettskydd, transaktion och ångra.

Filen läses enbart i minnet. Makron körs aldrig, externa länkar följs aldrig och formler utvärderas
bara med den egna säkra utvärderaren (app.formula).
"""
import datetime
import hashlib
import io
import json
import re
import zipfile
from decimal import Decimal

import openpyxl
from openpyxl.worksheet.formula import DataTableFormula

from . import history, money
from .calc import (ALL_KINDS, INCOME_KINDS, KIND_LABEL, METHODS, accounts_by_id, archived_in_year, direct_debit, eff,
                   payment_class, payroll_id, summarize)
from .db import new_series, reserve_id, audit, forget_account
from .formula import Evaluator, FormulaError, col_to_num, num_to_col, parse_ref, plain, references, tokenize
from .xlsx_util import (DEBIT_START, MERGED, META_COLUMNS, MIXED, NO, RESERVE_TYPES, YES, clean_text, move_years,
                        read_debit)

MAX_FILE = 15 * 1024 * 1024
MAX_UNZIPPED = 150 * 1024 * 1024
MAX_SUPP_CELLS = 500_000  # ifyllda celler i alla kompletterande blad. Fler avbryter importen, inget kapas.
MONTH_SHEETS = [str(i) for i in range(1, 13)]
SUPPLEMENTARY = ["ÄNDRA!!", "Blad2", "ÅRS Ekonomi", "Spar1", "Underhållstöd", "Unerhåll uträkning avdrag", "Blad1"]
YEAR_SHEET = "ÅRS Ekonomi"
MONTH_NAMES = ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september",
               "oktober", "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep",
               "okt", "nov", "dec"]

DEFAULT_MAPPING = {
    "gross": {"label": "B", "value": "C", "row": 2},
    "income": {"label": "B", "value": "C", "info": "D", "rows": [[4, 14]]},
    "fixed": {"label": "G", "value": "H", "marker": "F", "rows": [[2, 13], [16, 32]]},
    "review": {"label": "G", "value": "H", "marker": "F", "rows": [[14, 15]]},
    "subs": {"label": "K", "value": "L", "marker": "J", "rows": [[2, 30]]},
    "debts": {"label": "N", "value": "O", "rows": [[2, 15]]},
    "autogiro": {"label": "N", "value": "O", "rows": [[20, 30]]},
    "living": {"label": "B", "value": "C", "row": 20},
    "transport": {"label": "B", "value": "C", "row": 22},
    "tax": {"label": "B", "value": "C", "row": 23},
}
CONTROLS = {
    "C15": ("Nettoinkomster", "income_total"),
    "C18": ("Total räkningar (H33+L31+O31)", "bills_total"),
    "C29": ("Total räkningar, kopia (H33+L31+O31)", "bills_total"),
    "C19": ("Netto minus räkningar", "left"),
    "C21": ("Efter transport och skattereserv", "disposable"),
    "C24": ("Efter levnadsbudget", "extra"),
    "C26": ("Delsumma", None),
    "C27": ("Delsumma", None),
    "H33": ("Summa fasta räkningar", "fixed"),
    "L31": ("Summa abonnemang", "subs"),
    "O31": ("Summa autogiro", "autogiro"),
}
ANCHORS = {"gross": r"brutto", "living": r"levnad|leva\b|mat\s*&", "transport": r"transport",
           "tax": r"skatt|reserv"}
FIELD_NAME = {"gross": "bruttolön", "living": "levnadsbudget", "transport": "transport", "tax": "skattereserv",
              "income": "inkomster", "fixed": "fasta räkningar", "subs": "abonnemang", "autogiro": "autogiro",
              "review": "granskningsrader", "debts": "skuldsaldon"}
# Räknade rader får aldrig förväxlas med ett inmatat belopp.
DERIVED_RE = re.compile(r"^\s*(?:kvar(?!skatt)|summa|delsumma|total|disponib|efter|extra\s+spar|möjligt|övriga?\s+reserv)", re.I)
MAX_ROW = 80
# grupp: (summarad i mallen, första rad, tillåtet intervall för summans första rad, etikett på summaraden)
BLOCKS = {
    "income": (15, 4, (2, 8), re.compile(r"^\s*(?:(?:summa|totalt?)\b(?!.*(?:räkning|utgift))|(?:netto)?inkomster\b)", re.I)),
    "fixed": (33, 2, (1, 5), re.compile(r"^\s*(?:summa|totalt?)\b", re.I)),
    "subs": (31, 2, (1, 5), re.compile(r"^\s*(?:summa|totalt?)\b", re.I)),
    "autogiro": (31, 20, (10, 60), re.compile(r"^\s*(?:summa|totalt?)\b(?!.*(?:skuld|lån))", re.I)),
}
CONTROL_LABEL = {"C18": r"^(?!\s*(?:kvar|netto|delsumma)).*(?:räkning|total)", "C29": r"^(?!\s*kvar).*(?:total|räkning)", "C19": r"kvar(?!skatt)|netto",
                 "C21": r"kvar(?!skatt)|disponib|efter",
                 "C24": r"extra|spar|kvar(?!skatt)|efter", "C26": r"delsumma|fasta", "C27": r"delsumma|autogiro"}
METHOD_COLUMNS = {"fixed": ("AA", "Betalsätt fasta"), "subs": ("AB", "Betalsätt abonnemang"),
                  "autogiro": ("AC", "Betalsätt autogiro")}
STOP = "stop"
# Besvaras bara när valet faktiskt påverkar det som ska skrivas.
LINK_FLAGS = ("loan_link", "account_link", "replace_links")
# Bekräftelser i gränssnittet. Ett uttryckligt "stop" stoppar. Äldre API-klienter som inte känner till frågan kan
# utelämna den och får samma resultat som tidigare.
CONFIRM_FLAGS = ("year_mismatch", "replace_loss")
# Frågor om en enda rad. De faller bort när sammanfogning ändå behåller appens version av raden.
ROW_FLAGS = ("review", "recurring_mixed", "unknown_value", "debit_date")
YEAR_FLAG = "year_mismatch:Filen:år"
EXPORT_HEAD = "Export från KronSynq, år "
# Grupp på månadsbladet: nyckel på samlingsraden, kolumn för återkommande och tillåtna posttyper för delposter.
GROUP_META = {"income": ("inkomst", "rec_income", INCOME_KINDS), "fixed": ("fast", "rec_fixed", ("bill", "debt_payment")),
              "review": ("reserv", "rec_fixed", ("reserve_payment",)), "subs": ("abonnemang", "rec_subs", ("card_sub",)),
              "autogiro": ("autogiro", "rec_autogiro", ("autogiro", "savings_transfer"))}
DEBIT_COLUMNS = {"fixed": "debit_fixed", "review": "debit_fixed", "subs": "debit_subs", "autogiro": "debit_autogiro"}
RESERVE_PART_CLASS = {"reserv#skatt": "tax", "reserv#linser": "lenses"}  # delposter till H14 och H15
MERGED_RE = re.compile(r"(?:Övrigt|Övrigt sparande|Övriga kreditköp) \((\d+) poster\)")
CATEGORY = {"income": "Inkomst", "fixed": "Fasta räkningar", "subs": "Abonnemang", "autogiro": "Autogiro", "review": "Granskad"}
MONTH_FIELDS = (("gross", "gross"), ("living", "living_budget"))
ALLOC_LABEL = {"transport": "Transport", "tax": "Fordonsskatt & linser"}
SAVINGS_RE = re.compile(r"spar|fond|isk|buffert|pension|barn|aktie|kapital", re.I)
EXTRA_TYPES = {"Kreditkortsfaktura": None, "Transport": ("transport", None), "Övrig reserv": ("other", None),
               "Fordonsskatt": ("tax", "tax"), "Linser": ("tax", "lenses"), RESERVE_TYPES["tax"]: ("tax", None)}
TAX_RE = re.compile(r"skatt", re.I)
# Egen export: vilka konton C22, C23, H14 och H15 gäller. Rubriken avgör kolumnen, typen avgör raden.
MAIN_COLUMNS = {"main_type": ("AP", "Reservtyp för bladets celler"), "main_name": ("AQ", "Reservkonto för bladets celler"),
                "main_id": ("AR", "Reservkonto-id för bladets celler")}
VEHICLE_TAX = "Fordonsskatt (ur reserv)"
LENSES = "Linser ur reserv"
# Egna exporters fasta etiketter. Den äldre texten påstod att skatten var betald, vilket filen inte kan visa.
OWN_LABELS = {"fordonsskatt (betald ur reserv)": "Fordonsskatt", VEHICLE_TAX.lower(): "Fordonsskatt",
              LENSES.lower(): "Linser"}
_VEHICLE = r"(?:fordon|bil|mc|motorcykel|moped|husbil|husvagn|släp|släpvagn)"
VEHICLE_TAX_RE = re.compile(rf"\b(?:{_VEHICLE}s?|vägtrafik)[- ]?skatt(?:en|er|erna)?\b|"
                            rf"\bskatt(?:en)?\s+(?:för\s+|på\s+)?{_VEHICLE}(?:s|en|et|ar|arna|n)?\b", re.I)
OTHER_TAX_RE = re.compile(r"\b\w+skatt(?:en|er|erna)?\b", re.I)
LENS_RE = re.compile(r"\b(?:kontakt)?lins(?:er|erna|abonnemang)?\b", re.I)
RESERVE_RE = re.compile(r"\b\w*reserv(?:en|er|erna)?\b", re.I)
TRANSPORT_RESERVE_RE = re.compile(r"\btransport(?:en)?s?[- ]?reserv(?:en)?\b|\b(?:ur|från)\s+transport(?:en)?\b", re.I)
TAX_RESERVE_RE = re.compile(r"\b(?:fordons)?skatte?[- ]?reserv(?:en)?\b", re.I)


class ImportFailure(ValueError):
    pass


# ---------- hjälp ----------

def _rows(spec):
    out = []
    for a, b in spec["rows"]:
        out.extend(range(int(a), int(b) + 1))
    return out


def validate_mapping(m):
    if not m:
        return json.loads(json.dumps(DEFAULT_MAPPING))
    out = json.loads(json.dumps(DEFAULT_MAPPING))
    for key, spec in m.items():
        if key not in out or not isinstance(spec, dict):
            raise ImportFailure(f"Okänt mappningsfält: {key}")
        for k, v in spec.items():
            if k in ("label", "value", "info", "marker"):
                if not isinstance(v, str) or not re.fullmatch(r"[A-Z]{1,2}", v.upper()):
                    raise ImportFailure(f"Ogiltig kolumn för {key}.{k}")
                out[key][k] = v.upper()
            elif k == "row":
                if not isinstance(v, int) or not 1 <= v <= 500:
                    raise ImportFailure(f"Ogiltig rad för {key}")
                out[key][k] = v
            elif k == "rows":
                if not isinstance(v, list) or not v:
                    raise ImportFailure(f"Ogiltiga rader för {key}")
                rr = []
                for pair in v:
                    if (not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(x, int) for x in pair)
                            or not 1 <= pair[0] <= pair[1] <= 500):
                        raise ImportFailure(f"Ogiltigt radintervall för {key}")
                    rr.append(pair)
                out[key][k] = rr
            else:
                raise ImportFailure(f"Okänd nyckel {key}.{k}")
    return out


def check_container(data):
    if not data:
        raise ImportFailure("Filen är tom.")
    if len(data) > MAX_FILE:
        raise ImportFailure("Filen är större än 15 MB.")
    warnings = []
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ImportFailure("Filen är ingen giltig XLSX (inte ett zip-arkiv). Spara som .xlsx och försök igen.")
    names = z.namelist()
    if "xl/workbook.xml" not in names:
        raise ImportFailure("Filen saknar arbetsbok (xl/workbook.xml).")
    total = sum(i.file_size for i in z.infolist())
    if total > MAX_UNZIPPED or any(i.compress_size and i.file_size / i.compress_size > 200 for i in z.infolist()
                                   if i.file_size > 1_000_000):
        raise ImportFailure("Filen packas upp till för stor storlek och avvisas.")
    if any(n.lower().endswith("vbaproject.bin") for n in names):
        warnings.append("Filen innehåller makron. De ignoreras och körs aldrig.")
    if any(n.startswith("xl/externalLinks/") for n in names):
        warnings.append("Filen innehåller externa länkar. De följs aldrig; endast sparade värden används.")
    return warnings


def load_workbook(data):
    try:
        wb_f = openpyxl.load_workbook(io.BytesIO(data), data_only=False, keep_links=False, keep_vba=False)
        wb_v = openpyxl.load_workbook(io.BytesIO(data), data_only=True, keep_links=False, keep_vba=False)
    except Exception as e:  # openpyxl kastar många olika fel för trasiga filer
        raise ImportFailure(f"Filen kunde inte läsas som Excel-arbetsbok ({type(e).__name__}).")
    sheets, titles, extra = {}, {ws.title for ws in wb_f.worksheets}, 0
    for ws in wb_f.worksheets:
        # Namn som bara skiljer sig i blanksteg får inte skriva över varandra.
        name = ws.title.strip()
        if name != ws.title and (name in titles or name in sheets):
            name = ws.title
        month = name in MONTH_SHEETS
        # Läs bara celler som finns i filen. iter_rows går igenom hela ytan fram till den yttersta cellen
        # och ws.cell skapar nya celler, vilket låser minnet för ett glest blad.
        saved = wb_v[ws.title]._cells
        cells = {}
        for (r, col), c in sorted(ws._cells.items()):
            v = c.value
            if v is None:
                continue
            cached = saved[(r, col)].value if (r, col) in saved else None
            if isinstance(v, DataTableFormula):
                v = cached if cached is not None else "Datatabell utan sparat resultat"
            elif hasattr(v, "text"):  # ArrayFormula o.d.
                v = "=" + str(v.text).lstrip("=")
            if isinstance(v, str) and v.startswith("="):
                cells[(col, r)] = {"f": v, "v": cached}
            else:
                if hasattr(v, "isoformat"):
                    # Klockslag behålls i kompletterande blad. Månadsbladen använder bara datumet.
                    midnight = isinstance(v, datetime.datetime) and v.time() == datetime.time()
                    v = v.isoformat()[:10] if month or midnight else v.isoformat()
                cells[(col, r)] = {"f": None, "v": v}
        if not month:
            extra += len(cells)
            if extra > MAX_SUPP_CELLS:
                raise ImportFailure(f"De kompletterande bladen har fler än {MAX_SUPP_CELLS} ifyllda celler och kan inte "
                                    "sparas i sin helhet. Importen avbröts och inget har sparats.")
        sheets[name] = {"title": ws.title, "cells": cells}
    return sheets


def ref(c, r):
    return f"{num_to_col(c)}{r}"


class Book:
    def __init__(self, sheets):
        self.sheets = sheets
        self.ev = Evaluator(self._raw)
        self.no_cache = []

    def _raw(self, sheet, c, r):
        s = self.sheets.get(sheet) or self.sheets.get(str(sheet).strip())
        if not s:
            raise FormulaError(f"Bladet {sheet} saknas")
        cell = s["cells"].get((c, r))
        if not cell:
            return None
        if cell["f"]:
            return cell["v"] if cell["v"] is not None else cell["f"]
        return cell["v"]

    def cell(self, sheet, col, row):
        """Returnerar dict: raw, formula, cached, value (beräknat vid saknad cache), error."""
        c = col_to_num(col) if isinstance(col, str) else col
        cell = self.sheets[sheet]["cells"].get((c, row))
        out = {"ref": ref(c, row), "raw": None, "formula": None, "cached": None, "value": None, "error": None,
               "computed": False}
        if not cell:
            return out
        out["formula"] = cell["f"]
        out["cached"] = cell["v"]
        out["raw"] = cell["f"] or cell["v"]
        if cell["f"] and cell["v"] is None:
            out["computed"] = True
            try:
                out["value"] = self.ev.cell_value(sheet, c, row)
            except (FormulaError, RecursionError, TypeError) as e:
                out["error"] = str(e)
        else:
            out["value"] = cell["v"]
        return out


def amount_of(cellinfo):
    """(öre eller None, felmeddelande eller None)"""
    v = cellinfo["value"]
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, None
    if isinstance(v, bool):
        return None, "Sant/falskt i beloppscell"
    if isinstance(v, (int, float, Decimal)):
        try:
            return money.to_ore(v), None
        except money.AmountError as e:
            return None, str(e)
    try:
        return money.to_ore(str(v)), None
    except money.AmountError:
        return None, f"Texten '{str(v)[:40]}' är inget belopp"


def text_of(cellinfo):
    v = cellinfo["value"] if cellinfo["value"] is not None else cellinfo["raw"]
    if v is None:
        return ""
    v = plain(v)
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def guess_income_kind(label):
    l = label.lower()
    if re.search(r"bidrag|underhåll|pension(?!sspar)|csn-bidrag|försäkringskassa|föräldrapenning", l):
        return "benefit"
    if re.search(r"lön|netto", l):
        return "net_salary"
    return "other_income"


def payment_type(label):
    """tax, lenses, other eller unclear om etiketten säger något om skatt eller linser, annars None."""
    vehicle, rest = VEHICLE_TAX_RE.search(label), VEHICLE_TAX_RE.sub(" ", label)
    lenses = LENS_RE.search(rest)
    if TAX_RE.search(rest):
        return "other" if OTHER_TAX_RE.search(rest) and not (vehicle or lenses) else "unclear"
    if vehicle and lenses:
        return "unclear"
    return "tax" if vehicle else "lenses" if lenses else None


def reserve_hint(label, reserves):
    """Vilken reserv etiketten pekar ut och vad som återstår av etiketten.

    Returnerar (träff, rest). Träffen är en lista med konton, "transport", "tax", "unclear" (reserv utan namn),
    "both" eller None. Ett kontonamn räknas bara där etiketten anger det som reserv, inte var som helst i texten.
    """
    text = " ".join(label.split())
    named = []
    for a in reserves:
        name = _norm(a["name"])
        if not name or TRANSPORT_RESERVE_RE.fullmatch(name) or TAX_RESERVE_RE.fullmatch(name):
            continue  # ett allmänt namn skiljer inte kontot från andra reserver av samma typ
        n = re.escape(name)
        word = rf"(?<!\w){n}(?!\w)"
        places = [rf"\b(?:ur|från)\s+(?:(?:reserven|reserv|kontot)\s+)?{word}",
                  rf"\breserv(?:en|konto|kontot)?\s+{word}", rf"(?<!\w){n}(?:s|en)?[- ]?reserv(?:en)?\b"]
        if RESERVE_RE.search(name):
            places.append(rf"(?<!\w){n}(?:en)?(?!\w)")
        if any(re.search(p, text, re.I) for p in places):
            named.append((name, rf"(?<!\w){n}", a))
    # Resa ska inte räknas som träff när etiketten anger Resa USA.
    named = [x for x in named if not any(x[0] != y[0] and x[0] in y[0] for y in named)]
    rest = text
    for _, word, _ in named:
        rest = re.sub(word, " ", rest, flags=re.I)
    if named:
        return [a for _, _, a in named], rest
    transport, tax = TRANSPORT_RESERVE_RE.search(text), TAX_RESERVE_RE.search(text)
    rest = TAX_RESERVE_RE.sub(" ", TRANSPORT_RESERVE_RE.sub(" ", text))
    if transport or tax:
        return "both" if transport and tax else "transport" if transport else "tax", rest
    return "unclear" if RESERVE_RE.search(text) else None, rest


_MONTH = "(?:jan|feb|mar|apr|maj|jun|jul|aug|sep|okt|nov|dec)[a-z]*"
PAY_DAY_RE = re.compile(
    r"(?:(?:utbet\.?|ut|utbetalas|utbetald|utbetalning(?:sdag)?|betalas|betald|lönedag|löneutbetalning|lön|kommer|varje månad|dag)"
    r"\s*:?\s*)*(?:den\s+)?(\d{1,2})(?:\s*:\s*[ea]|\.)?"
    rf"(?:\s*/\s*\d{{1,2}}|\s+{_MONTH}(?:\s+\d{{4}})?|\s+(?:varje|i)\s+(?:månad(?:en)?|mån))?", re.I)
ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-(\d{2})")


def merge_group(item, has_method):
    """Poster som får dela samlingsrad: samma effekt på sparande, autogiro och kreditköp."""
    saving = item.get("kind") == "savings_transfer"
    if item.get("method") == "kreditkort":
        return saving, "kreditkort"
    if has_method and direct_debit(item):
        return saving, "autogiro"
    return saving, "manuell" if has_method else ""


def _file_year(marked, filename, sheets):
    """Året i en egen export: kolumnen på månadsbladen, exportens filnamn eller rubriken på bladet ÄNDRA!!."""
    if marked:
        return marked[0]
    name = re.fullmatch(r"kronsynq-(\d{4})(?:\s*\(\d+\))?\.xlsx", filename or "", re.I)
    head = sheets.get("ÄNDRA!!", {}).get("cells", {}).get((1, 1), {}).get("v")
    text = re.match(re.escape(EXPORT_HEAD) + r"(\d{4})", head) if isinstance(head, str) else None
    return int((name or text).group(1)) if name or text else None


def pay_day_of(info):
    """Dag i månaden om texten tydligt anger en dag, t.ex. 25, 25:e eller den 25. Andra tal i en anteckning är ingen dag."""
    days = set()
    for part in re.split(r"[,;()\n]", info or ""):
        m = ISO_DATE_RE.fullmatch(part.strip()) or PAY_DAY_RE.fullmatch(part.strip())
        if m and 1 <= int(m.group(1)) <= 31:
            days.add(int(m.group(1)))
    return days.pop() if len(days) == 1 else None


# ---------- bladets uppbyggnad ----------

def _sum_rows(formula, sheet, col, row):
    """Rader som en ren summaformel (SUM och +) omfattar i samma kolumn ovanför cellen, annars None."""
    try:
        toks = tokenize(formula)
    except FormulaError:
        return None
    rows = set()
    for kind, val in toks:
        if kind == "ref":
            sh, c1, r1, c2, r2 = parse_ref(val, sheet)
            if sh != sheet or c1 != col or c2 != col or r2 >= row:
                return None
            rows.update(range(r1, r2 + 1))
        elif not (kind == "func" and val.upper() in ("SUM", "SUMMA")) and (kind, val) not in (
                ("op", "+"), ("op", ")"), ("op", ","), ("op", ";")):
            return None
    return rows if len(rows) > 1 else None


def _segments(rows):
    out = []
    for r in sorted(rows):
        if out and out[-1][1] == r - 1:
            out[-1][1] = r
        else:
            out.append([r, r])
    return out


def _layout(book, sname, mp, manual, flag, head=None):
    """Hittar flyttade rader via summarader och etiketter. mp ändras på plats, manuellt angivna rader rörs aldrig.

    Säkra träffar används och redovisas. Osäkra ger flaggan 'layout' som stoppar importen tills användaren valt.
    """
    def lab(col, r):
        return text_of(book.cell(sname, col, r))

    def amt(col, r):
        return amount_of(book.cell(sname, col, r))[0]

    def block(cref, text):
        flag("layout", sname, cref, f"Blad {sname} {cref}: {text}",
             [{"value": STOP, "label": "Stoppa importen (ange kolumnmappning)"},
              {"value": "accept", "label": "Jag har kontrollerat, fortsätt"}], STOP)

    sums, covered, extra_rows, shifted = {}, {}, {}, False
    for key, (default, start, (lo, hi), pat) in BLOCKS.items():
        spec = mp[key]
        c = col_to_num(spec["value"])
        found = {}
        for r in range(start + 1, MAX_ROW + 1):
            f = book.cell(sname, c, r)["formula"]
            rows = _sum_rows(f, sname, c, r) if f else None
            if rows and lo <= min(rows) <= hi:
                found[r] = rows
        if found:
            widest = max(max(v) for v in found.values())
            s = min(r for r, v in found.items() if max(v) == widest)
            covered[key] = found[s]
            if key not in manual and len({frozenset(v) for v in found.values()}) > 1:
                block(f"{spec['value']}{s}", f"flera olika summarader för {FIELD_NAME[key]} (rad "
                      f"{', '.join(map(str, sorted(found)))}). Rad {s} används som summa. En delsumma bland raderna "
                      "kan räknas dubbelt.")
        elif pat.search(lab(spec["label"], default)):
            s = default
        else:
            s = next((r for r in range(start + 1, MAX_ROW + 1) if pat.search(lab(spec["label"], r))), None)
        sums[key] = s
        if key in manual:
            if s is not None and s in _rows(spec):
                sums[key] = None
            continue
        if s is None:
            here = book.cell(sname, c, default)
            if here["formula"] and any(x[0] == sname for x in references(here["formula"], sname)):
                sums[key] = default  # annan formel på summans plats är ett kontrollvärde
            elif amt(c, default):
                before = sum(amt(c, r) or 0 for r in range(start, default))
                if amt(c, default) == before:
                    sums[key] = default
                else:
                    spec["rows"][-1][1] = default
                    extra_rows[key] = {default}
        elif s != default:
            shifted = True
            flag("moved_row", sname, f"{spec['value']}{s}", f"Blad {sname}: summaraden för {FIELD_NAME[key]} hittades "
                 f"på rad {s} i stället för rad {default}. Raderna ovanför läses in.",
                 data={"field": key, "from": default, "to": s})

    # enstaka belopp i kolumn C
    income = mp["income"]
    first_scalar = (sums["income"] or 15) + 1
    hits = {}
    for key in ("gross", "living", "transport", "tax"):
        spec = mp[key]
        area = range(1, 16) if key == "gross" else range(first_scalar, MAX_ROW + 1)
        rows = [r for r in area if re.search(ANCHORS[key], lab(spec["label"], r), re.I)
                and not DERIVED_RE.search(lab(spec["label"], r))]
        if key == "tax":
            rows = [r for r in rows if not re.search(ANCHORS["transport"], lab(spec["label"], r), re.I)]
            foreign = [r for r in rows if payment_type(lab(spec["label"], r)) == "other"]
            rows = [r for r in rows if r not in foreign]
            rows = [r for r in rows if TAX_RE.search(lab(spec["label"], r))] or rows
            if key not in manual and spec["row"] in foreign and not rows:
                r = spec["row"]
                if amt(spec["value"], r):
                    block(f"{spec['value']}{r}", f"'{lab(spec['label'], r)}' är inte fordonsskatt och läses inte som "
                          "avsättning till skattereserven. Ange raden under kolumnmappning om beloppet ändå hör dit.")
                spec["row"] = None
        hits[key] = rows
        if key not in manual and spec["row"] not in rows and len(rows) == 1:
            shifted = True
            flag("moved_row", sname, f"{spec['label']}{rows[0]}",
                 f"Blad {sname}: etiketten för {FIELD_NAME[key]} hittades på rad {rows[0]} i stället för rad "
                 f"{spec['row']}. Den flyttade raden används.",
                 data={"field": key, "from": spec["row"], "to": rows[0]})
            spec["row"] = rows[0]
    hits = {k: v for k, v in hits.items() if mp[k]["row"] is not None}
    known = {mp[k]["row"] for k in hits if mp[k]["row"] in hits[k] or k in manual}
    for key, rows in hits.items():
        spec = mp[key]
        if key in manual or spec["row"] in rows:
            continue
        cref, label = f"{spec['value']}{spec['row']}", lab(spec["label"], spec["row"])
        if len(rows) > 1:
            block(cref, f"flera rader kan vara {FIELD_NAME[key]} (rad {', '.join(map(str, rows))}). Inget belopp läses.")
            spec["row"] = None
        elif shifted or DERIVED_RE.search(label) or spec["row"] in known:
            # Platsen är inte längre pålitlig. Fråga om det finns ett inmatat belopp som kan höra hit.
            area = range(1, 4) if key == "gross" else range(first_scalar, MAX_ROW + 1)
            maybe = [r for r in area if r not in known and amt(spec["value"], r)
                     and not book.cell(sname, spec["value"], r)["formula"]
                     and not DERIVED_RE.search(lab(spec["label"], r))]
            if maybe:
                block(cref, f"raden för {FIELD_NAME[key]} hittades inte. Möjliga rader: "
                      f"{', '.join(map(str, maybe))}. Inget belopp läses.")
            spec["row"] = None
        elif label and amt(spec["value"], spec["row"]):
            flag("label_check", sname, cref, f"Blad {sname} {cref}: '{label}' läses som {FIELD_NAME[key]} "
                 "utifrån radens plats. Kontrollera beloppet.")

    # grupper vars summarad har flyttats
    def moved(key):
        return key not in manual and sums[key] and sums[key] != BLOCKS[key][0]

    if moved("income"):
        start = 4 + max(0, (mp["gross"]["row"] or 2) - 2)
        if "income" in covered and min(covered["income"]) > (mp["gross"]["row"] or 2):
            start = min(start, min(covered["income"]))
        income["rows"] = [[start, max(start, sums["income"] - 1)]]
    if moved("subs"):
        mp["subs"]["rows"] = [[2, max(2, sums["subs"] - 1)]]

    review = mp["review"]
    tax_rows, lens_rows = {review["rows"][0][0]}, {15}
    if "fixed" not in manual and sums["fixed"]:
        end, delta = sums["fixed"] - 1, sums["fixed"] - 33
        cov = covered.get("fixed") or set()
        gap = [r for r in range(min(cov), max(cov)) if r not in cov] if cov else []
        lo, hi = sorted((14, 14 + delta))
        if "review" in manual:
            rev = _rows(review)
        elif 1 <= len(gap) <= 4 and len(_segments(gap)) == 1 and gap[0] <= hi + 1 and gap[-1] >= lo:
            rev = gap
        elif delta:
            def like(r, pat):
                return re.search(pat, lab(mp["fixed"]["label"], r), re.I)
            named = [r for r in range(lo, hi + 1) if like(r, r"fordonsskatt|ur reserv")]
            first = named[0] if len(named) == 1 else None
            # raderna kan ha glidit isär: ta även med senare rader vars etikett pekar på reserv eller kort
            rev = [r for r in range(first or lo, hi + 2)
                   if (first and r <= first + 1) or like(r, r"skatt|lins|reserv|kreditkort")]
            if not first:
                tax_rows = lens_rows = set(rev)
        else:
            rev = [14, 15]
        rev = [r for r in rev if r <= end]
        if "review" not in manual and rev and rev != [14, 15]:
            review["rows"] = _segments(rev)
            if tax_rows is not lens_rows:
                tax_rows, lens_rows = {rev[0]}, set(rev[1:])
        if delta or rev != [14, 15]:
            mp["fixed"]["rows"] = _segments(set(range(2, end + 1)) - set(rev)) or [[2, 2]]
    elif "fixed" in manual and "review" not in manual:
        rest = set(_rows(review)) - set(_rows(mp["fixed"]))
        review["rows"] = _segments(rest)

    if moved("autogiro"):
        delta = sums["autogiro"] - 31
        cov = covered.get("autogiro")
        start = min(cov) if cov else 20
        if not cov and abs(delta) > 4:
            block(f"{mp['autogiro']['value']}{sums['autogiro']}",
                  "summaraden för autogiro har flyttats långt och saknar summaformel. Gränsen mot skuldsaldon är osäker.")
        mp["autogiro"]["rows"] = [[start, max(start, sums["autogiro"] - 1)]]
        if "debts" not in manual:
            end = 15 + (start - 20) if start != 20 else min(15 + max(delta, 0), 19)
            mp["debts"]["rows"] = [[2, max(2, end)]]

    # belopp i en flyttad grupp som arbetsbokens egen summa inte räknar med
    for key in BLOCKS:
        if moved(key) and key in covered:
            extra_rows[key] = set(_rows(mp[key])) - covered[key]

    # rubrikraden i en egen export är ingen post även om den har flyttats ned
    for key in ("fixed", "subs", "debts"):
        if head and key not in manual:
            mp[key]["rows"] = [[max(a, head + 1), b] for a, b in mp[key]["rows"] if b > head]

    # samma cell får aldrig läsas som två olika poster
    owner = {}
    for key, spec in mp.items():
        for r in ([spec["row"]] if "row" in spec else _rows(spec)):
            if r is None or amt(spec["value"], r) is None:
                continue
            other = owner.setdefault((spec["value"], r), key)
            if other != key:
                block(f"{spec['value']}{r}", f"cellen är mappad både som {FIELD_NAME[other]} och {FIELD_NAME[key]}. "
                      "Den läses bara en gång.")

    # kontrollvärden följer närmaste kända rad
    controls = {}
    anchors = [(15, sums["income"])] + [(DEFAULT_MAPPING[k]["row"], mp[k]["row"]) for k in ("living", "transport", "tax")]
    anchors = [(d, r) for d, r in anchors if r]
    steady = all(d == r for d, r in anchors)
    last = 0
    for cref in sorted(CONTROLS, key=lambda x: int(x[1:])):
        col, row = re.match(r"([A-Z]+)(\d+)", cref).groups()
        row = int(row)
        key = {"C15": "income", "H33": "fixed", "L31": "subs", "O31": "autogiro"}.get(cref)
        if key:
            r = sums[key]
            if r is None and key not in extra_rows and key not in manual:
                r = row
            controls[cref] = (mp[key]["value"], r)
            continue
        col = mp["income"]["value"]
        near = sorted(anchors, key=lambda x: (x[0] > row, abs(x[0] - row)))
        tries = [row + r - d for d, r in near] + [row + n for n in range(1, 6)]
        r = next((r for r in tries if r > last and re.search(
            CONTROL_LABEL[cref], lab(mp["income"]["label"], r), re.I)), None)
        if r is None and steady and row > last and amt(col, row) is not None:
            r = row  # egen etikett på mallens plats
        controls[cref], last = (col, r), r or last
    return {"extra": extra_rows, "tax_rows": tax_rows, "lens_rows": lens_rows, "controls": controls}


# ---------- analys ----------

def analyze(data, year, mapping=None, filename="", conn=None):
    warnings = check_container(data)
    given = mapping or {}
    mapping = validate_mapping(mapping)
    manual = {k for k, spec in given.items() if "row" in spec or "rows" in spec}
    sheets = load_workbook(data)
    book = Book(sheets)
    sha = hashlib.sha256(data).hexdigest()
    flags, unmapped, months = [], [], []
    file_years, unsure = [], {}  # unsure: {blad: celler där det inte framgår om posten är återkommande}
    debits = []  # (blad, post) för autogiro i egen export
    any_recurring = False
    reserves = [] if conn is None else [dict(r) for r in conn.execute(
        "SELECT id, name, purpose FROM accounts WHERE kind='reserve' AND archived=0 ORDER BY id")]

    def flag(ftype, sheet, cref, text, options=None, default=None, data=None):
        fid = base = f"{ftype}:{sheet}:{cref}"
        n = 1
        while any(f["id"] == fid for f in flags):
            n += 1
            fid = f"{base}#{n}"
        flags.append({"id": fid, "type": ftype, "sheet": sheet, "ref": cref, "text": text,
                      "options": options or [], "default": default, "data": data or {}})
        return fid

    month_names = [s for s in MONTH_SHEETS if s in sheets]
    if not month_names:
        raise ImportFailure("Hittade inga månadsblad (1–12). Kontrollera att det är rätt fil.")
    other = [s for s in sheets if s not in MONTH_SHEETS]
    for s in other:
        if s not in SUPPLEMENTARY:
            warnings.append(f"Okänt blad '{s}' sparas som underlag för manuell mappning.")
    missing = [s for s in SUPPLEMENTARY if s not in sheets]
    if missing:
        warnings.append("Blad som saknas jämfört med referensstrukturen: " + ", ".join(missing))

    for sname in month_names:
        mnum = int(sname)
        used = set()
        mp = json.loads(json.dumps(mapping))
        first_flag = len(flags)
        # rubrikraden i egen export kan ha flyttats
        head = next((r for r in range(1, 11) if text_of(book.cell(sname, "R", r)) == "Typ för fast utgift"), None)
        lay = _layout(book, sname, mp, manual, flag, head)
        read = set()  # beloppsceller som redan lästs

        def take(col, row):
            c = col_to_num(col)
            used.add((c, row))
            return book.cell(sname, c, row)

        def single(key):
            spec = mp[key]
            if spec["row"] is None or (spec["value"], spec["row"]) in read:
                return None, None
            read.add((spec["value"], spec["row"]))
            take(spec["label"], spec["row"])
            ci = take(spec["value"], spec["row"])
            amt, err = amount_of(ci)
            if err or ci["error"]:
                metrics = {"living": ["extra"], "gross": []}.get(key, ["disposable", "extra"])
                unknown[key] = flag(
                    "unknown_value", sname, ci["ref"], f"Blad {sname} {ci['ref']}: {FIELD_NAME[key]} är okänd. "
                    f"{unreadable(ci, err)} Ange beloppet i filen och läs in den igen, eller välj hantering.",
                    [{"value": STOP, "label": "Välj… (stoppar importen)"},
                     {"value": "zero", "label": "Räkna som 0 kr"},
                     {"value": "skip", "label": f"Hoppa över hela blad {sname}"}], STOP, {"field": key, "metrics": metrics})
                return None, ci
            return amt, ci

        def unreadable(ci, err):
            return (f"Formeln {ci['formula']} saknar sparat resultat och kan inte beräknas ({ci['error']})."
                    if ci["error"] else f"{err}.")

        unknown = {}  # fält på bladet som inte går att läsa. Okänt är inte samma sak som noll.
        fields = {}
        refs = {}
        given_fields = []  # angivna belopp, även 0
        for key in ("gross", "living", "transport", "tax"):
            amt, ci = single(key)
            fields[key] = amt or 0
            refs[key] = ci["ref"] if ci else None
            if amt is not None:
                given_fields.append(key)

        items = []

        extended = head is not None
        head = head or 1
        # Tekniska uppgifter i egen export. Rubriken avgör kolumnen.
        titles = {title: key for key, (_, title) in {**META_COLUMNS, **MAIN_COLUMNS}.items()}
        meta = {}
        if extended:
            for c, r in sorted(sheets[sname]["cells"]):
                if r == head and text_of(book.cell(sname, c, r)) in titles:
                    meta.setdefault(titles[text_of(book.cell(sname, c, r))], c)
            used.update(x for x in sheets[sname]["cells"] if x[0] in meta.values() and x[1] >= head)
        typed = extended and text_of(book.cell(sname, "Q", head)) == "Typ för autogiro"

        def info_of(key, row):
            return text_of(book.cell(sname, meta[key], row)) if key in meta else ""

        def tab_of(it, key, row):
            if it["kind"] not in ("card_sub", "autogiro", "bill"):
                return
            name = info_of(key, row)
            if name and (len(name) > 40 or clean_text(name) != name):
                flag("invalid_tab", sname, it["ref"], f"Blad {sname} {it['ref']} har ett ogiltigt fliknamn. "
                     "Posten läses in utan fliknamn. Använd högst 40 tecken.")
            elif name:
                it["payment_group"] = name

        def recurring_of(key, row, cref, label, amount):
            """Uppgifter om posten är återkommande: {} om det är okänt, annars recurring eller en fråga."""
            nonlocal any_recurring
            text = info_of(key, row)
            any_recurring = any_recurring or key in meta
            if text in (YES, NO):
                return {"recurring": int(text == YES)}
            if text == MIXED:
                return {"rec_flag": flag(
                    "recurring_mixed", sname, cref, f"Blad {sname} {cref} '{label}' ({money.fmt(amount)}): beloppet består av både "
                    "återkommande poster och engångsposter. Välj hur den sammanlagda posten ska upprepas.",
                    [{"value": STOP, "label": "Välj… (stoppar importen)"}, {"value": "1", "label": "Återkommande"},
                     {"value": "0", "label": "Engångspost"}], STOP)}
            unsure.setdefault(sname, []).append(cref)
            return {}

        def debit_of(key, row, it):
            """Dragningsregeln för autogiro i egen export. Saknas den redovisas posten, eftersom regeln då är okänd."""
            text = info_of(key, row)
            if not extended or not direct_debit(it) or not (text or it["amount"]):
                return
            if it.get("role") == "total" and text == MIXED:
                next(f for f in flags if f["id"] == it["merged_flag"])["text"] += (
                    " Delposterna har olika dragningsdatum. En samlad post dras från månadens början.")
                return
            debits.append((sname, it))
            it["debit_known"] = bool(text)
            if not text:
                return
            try:
                it["due"], it["anchor"] = read_debit(text)
            except ValueError:
                cref = ref(meta[key], row)
                it["debit_flag"] = flag(
                    "debit_date", sname, it["ref"], f"Blad {sname} {it['ref']} '{it['label']}' ({money.fmt(it['amount'])}): "
                    f"'{text[:40]}' i {cref} är inget dragningsdatum. Skriv ett datum som ÅÅÅÅ-MM-DD i filen och läs in den "
                    "igen, eller välj månadens början.",
                    [{"value": STOP, "label": "Välj… (stoppar importen)"}, {"value": "start", "label": DEBIT_START}], STOP)

        def income_kind(it, key, row):
            """Inkomsttypen i egen export. Saknas den tolkas namnet som förut. En okänd typ redovisas med ett val."""
            guess, text = guess_income_kind(it["label"]), " ".join(info_of(key, row).split())
            kind = next((k for k in INCOME_KINDS if KIND_LABEL[k].casefold() == text.casefold()), None)
            if text and not kind:
                it["flag"] = flag(
                    "income_kind", sname, it["ref"], f"Blad {sname} {it['ref']} '{it['label']}' ({money.fmt(it['amount'])}): "
                    f"inkomsttypen '{text[:40]}' i {ref(meta[key], row)} är okänd. Förslaget utgår från namnet.",
                    [{"value": k, "label": KIND_LABEL[k]} for k in INCOME_KINDS], guess)
            it["kind_known"] = bool(kind)
            return kind or guess

        # Delposter till samlingsrader i egen export: {nyckel: rader}
        parts = {}
        for c, r in sorted(sheets[sname]["cells"]):
            if c == meta.get("part_of") and r > head:
                parts.setdefault(info_of("part_of", r), []).append(r)
        if re.fullmatch(r"\d{4}", info_of("year", head + 1)):
            file_years.append(int(info_of("year", head + 1)))

        def merged_key(group, row):
            """Samlingsradens nyckel om den har delposter i filen."""
            return next((k for k in info_of("merged", row).split(", ") if k.partition("#")[0] == group and k in parts), None)

        def part_items(group, key):
            """Delposterna och om någon av dem inte gick att läsa."""
            out, broken = [], False
            _, _, kinds = GROUP_META[group]
            for r in parts[key]:
                ci = book.cell(sname, meta["part_amount"], r) if "part_amount" in meta else None
                amt, err = amount_of(ci) if ci else (None, "belopp saknas")
                if err or amt is None:
                    broken = True
                    continue
                kind = next((k for k in kinds if KIND_LABEL[k] == info_of("part_kind", r)), None)
                label = info_of("part_label", r) or f"Utan etikett ({ci['ref']})"
                it = {"ref": ci["ref"], "label": label, "amount": amt, "group": group, "marker": info_of("part_marker", r),
                      "info": info_of("part_note", r), "empty": False, "kind": kind or kinds[0],
                      **recurring_of("part_rec", r, ci["ref"], label, amt)}
                if group == "income":
                    it["kind"] = income_kind(it, "part_kind", r)
                    day = info_of("part_day", r)
                    it["pay_day"] = int(day) if re.fullmatch(r"\d{1,2}", day) and 1 <= int(day) <= 31 else None
                else:
                    method = info_of("part_method", r).lower()
                    if method in METHODS:
                        it["method"] = method
                if group == "review":
                    it.update(account_ref=main_ref("tax"), payment_class=RESERVE_PART_CLASS.get(key, "tax"))
                if it["kind"] == "savings_transfer" and (info_of("part_acc", r) or info_of("part_acc_id", r)):
                    akind = info_of("part_acc_kind", r)
                    it["account_ref"] = _account_ref(akind if akind in ("bank", "isk") else "savings",
                                                     info_of("part_acc", r), info_of("part_acc_id", r), akind)
                if it["kind"] == "debt_payment":
                    it.update(loan_split(it, *(amount_of(book.cell(sname, meta[k], r))[0] if k in meta else None
                                               for k in ("part_amort", "part_interest"))),
                              debt=info_of("part_debt", r), debt_file_id=_file_id(info_of("part_debt_id", r), "L"))
                tab_of(it, "part_tab", r)
                debit_of("part_debit", r, it)
                out.append(it)
            return out, broken

        def loan_split(it, amort, interest):
            if (amort or 0) + (interest or 0) != it["amount"]:
                flag("loan_split", sname, it["ref"], "Betalningen avviker från amortering och ränta. Fördelningen utelämnas.")
                amort = interest = None
            return {"amort": amort, "interest": interest}

        def main_ref(purpose):
            """Kontot för bladets egna celler. Äldre filer saknar uppgiften."""
            rows = sorted(r for c, r in sheets[sname]["cells"] if c == meta.get("main_type") and r > head)
            r = next((r for r in rows if info_of("main_type", r) == RESERVE_TYPES[purpose]), None)
            out = _account_ref(purpose, info_of("main_name", r) if r else "", info_of("main_id", r) if r else "")
            return {**out, "main": True}

        methods = {}
        for group, (col, title) in METHOD_COLUMNS.items():
            if text_of(book.cell(sname, col, head)) == title:
                take(col, head)
                methods[group] = col
        # H14 och H15 delar kolumn med fasta räkningar. Exporter före 0.4.2 angav inget betalsätt för dem.
        method_cols = {**methods, **({"review": methods["fixed"]} if "fixed" in methods else {})}
        older_methods = extended and "method_extra" not in meta
        no_method = []  # reservbetalningar och kortfakturor där en äldre export inte anger betalsättet

        def read_method(it, text, cref):
            """Betalsättet i filen. Okänd text utelämnas och redovisas."""
            method = text.lower()
            if method in METHODS:
                it["method"] = method
            else:
                flag("method_check", sname, cref, f"Blad {sname} {cref}: "
                     f"betalsättet '{method[:40]}' är okänt och utelämnas. Kontrollera kassaflödet.")
        if extended:
            for col in "QRSTU":
                take(col,head)
            other_row = next((r for r in range(16, MAX_ROW + 1)
                              if text_of(book.cell(sname, "B", r)) == "Övriga reserver"), None)
            if other_row and ("C", other_row) not in read:
                read.add(("C", other_row))
                take("B",other_row)
                other_cell = take("C",other_row)
                other_value, err = amount_of(other_cell)
                if err:
                    flag("text_amount",sname,f"C{other_row}",err)
                lines, broken = [], False
                if "alloc_amount" in meta:
                    for r in sorted(r for c, r in sheets[sname]["cells"] if c == meta["alloc_amount"] and r > head):
                        ci = book.cell(sname, meta["alloc_amount"], r)
                        amt, err = amount_of(ci)
                        if err or ci["error"]:
                            broken = True
                            flag("text_amount", sname, ci["ref"], f"Blad {sname} {ci['ref']}: {err or ci['error']}. Raden hoppas över.")
                        elif amt is not None:
                            label, name = info_of("alloc_label", r), info_of("alloc_name", r)
                            cls = next((k for k, v in RESERVE_TYPES.items() if v == info_of("alloc_type", r)), "other")
                            lines.append(dict(kind="reserve_alloc", label=label or name or "Övriga reserver", ref=ci["ref"],
                                              amount=amt, group="other", marker="", info="", empty=False,
                                              **recurring_of("rec_alloc", r, ci["ref"], label, amt),
                                              account_ref=_account_ref(cls, name, info_of("alloc_id", r),
                                                                       purpose=_custom_purpose(info_of("alloc_type", r)))))
                if lines:
                    items.extend(lines)
                    if broken or sum(i["amount"] for i in lines) != (other_value or 0):
                        flag("reserve_sum", sname, f"C{other_row}", f"Blad {sname} C{other_row}: övriga reserver är "
                             f"{money.fmt(other_value or 0)} men raderna per konto är tillsammans "
                             f"{money.fmt(sum(i['amount'] for i in lines))}. Beloppen läses från raderna. Rätta kolumnen "
                             f"{META_COLUMNS['alloc_amount'][1]} i filen om summan i C{other_row} är rätt.",
                             [{"value": STOP, "label": "Välj… (stoppar importen)"},
                              {"value": "rows", "label": "Använd raderna per konto"}], STOP)
                elif other_value:
                    items.append(dict(kind="reserve_alloc", label="Övriga reserver", ref=f"C{other_row}",
                                      amount=other_value, group="other", marker="", info="", empty=False,
                                      **recurring_of("rec_alloc", 0, f"C{other_row}", "Övriga reserver", other_value),
                                      account_ref=_account_ref("other", None, "")))
                elif other_cell["error"] or err:
                    flag("unknown_value", sname, f"C{other_row}", f"Blad {sname} C{other_row}: övriga reserver är okända. "
                         f"{unreadable(other_cell, err)}",
                         [{"value": STOP, "label": "Välj… (stoppar importen)"},
                          {"value": "zero", "label": "Importera utan avsättningen"},
                          {"value": "skip", "label": f"Hoppa över hela blad {sname}"}], STOP,
                         {"metrics": ["disposable", "extra"]})

        def add_rows(group, kind_fn):
            spec = mp[group]
            for r in _rows(spec):
                if (spec["value"], r) in read:
                    continue
                read.add((spec["value"], r))
                lab_ci = take(spec["label"], r)
                val_ci = take(spec["value"], r)
                info_ci = take(spec["info"], r) if spec.get("info") else None
                mark_ci = take(spec["marker"], r) if spec.get("marker") else None
                label = text_of(lab_ci)
                amt, err = amount_of(val_ci)
                broken = val_ci["error"] is not None  # formel utan sparat resultat som inte går att beräkna
                key = merged_key(GROUP_META[group][0], r)
                lines, unread = part_items(group, key) if key else ([], False)
                if lines:
                    total = sum(i["amount"] for i in lines)
                    if group in method_cols:
                        take(method_cols[group], r)  # delposterna har egna betalsätt
                    if not unread and total == (amt or 0) and not (err or broken):
                        items.extend(lines)  # samlingsraden är bara en summa av delposterna
                        continue
                    shown = "är okänt" if err or broken else f"är {money.fmt(amt or 0)}"
                    fid = flag("merged_row", sname, val_ci["ref"], f"Blad {sname} {val_ci['ref']} '{label}': beloppet {shown} "
                               f"men delposterna är tillsammans {money.fmt(total)}"
                               + (" och alla kunde inte läsas" if unread else "") + ". Välj vilket som gäller.",
                               [{"value": STOP, "label": "Välj… (stoppar importen)"},
                                {"value": "parts", "label": f"Använd de {len(lines)} delposterna, {money.fmt(total)}"},
                                *([] if err or broken else [
                                    {"value": "total", "label": f"Använd en samlad post, {money.fmt(amt or 0)}"}])], STOP,
                               {"parts": [i["ref"] for i in lines]})
                    items.extend({**i, "role": "part", "merged_flag": fid} for i in lines)
                    if err or broken:
                        continue
                if err:
                    flag("text_amount", sname, val_ci["ref"], f"Blad {sname} {val_ci['ref']}: {err}. Raden hoppas över.")
                    continue
                if not label and amt is None and not broken:
                    continue
                if group == "review" and not amt:
                    if broken:
                        flag("unknown_value", sname, val_ci["ref"], f"Blad {sname} {val_ci['ref']} '{label}': beloppet är okänt. "
                             + unreadable(val_ci, err),
                             [{"value": STOP, "label": "Välj… (stoppar importen)"},
                              {"value": "ignore", "label": "Importera inte raden"},
                              {"value": "skip", "label": f"Hoppa över hela blad {sname}"}], STOP, {"metrics": []})
                    continue  # tom/noll granskningsrad = ingen betalning denna månad
                it = {"ref": val_ci["ref"], "label": label or f"Utan etikett ({val_ci['ref']})", "amount": amt or 0,
                      "group": group, "marker": text_of(mark_ci) if mark_ci else "",
                      "info": text_of(info_ci) if info_ci else "", "empty": amt is None}
                if lines:
                    it.update(role="total", merged_flag=fid, recurring=1)
                elif not (key or extended and MERGED_RE.fullmatch(label)):
                    it.update(recurring_of(GROUP_META[group][1], r, it["ref"], it["label"], it["amount"]))
                if extended and not lines and (old := MERGED_RE.fullmatch(label)):
                    it["merged"] = int(old.group(1))  # äldre export utan delposter
                    flag("merged_old", sname, it["ref"], f"Blad {sname} {it['ref']} '{label}' ({money.fmt(it['amount'])}) är en "
                         "samlingsrad utan delposter. Namn, konton samt lån, ränta och amortering framgår inte av filen. "
                         "Exportera på nytt från den här versionen om uppgifterna finns kvar i KronSynq.")
                if extended and group=="autogiro" and text_of(take("Q",r))=="Sparande":
                    it["kind"]="savings_transfer"
                    if info_of("sav_name", r) or info_of("sav_id", r):
                        kind = info_of("sav_kind", r)
                        it["account_ref"] = _account_ref(kind if kind in ("bank", "isk") else "savings",
                                                         info_of("sav_name", r), info_of("sav_id", r), kind)
                elif typed and group == "autogiro" and text_of(take("Q", r)) == "Autogiro":
                    it["kind"] = "autogiro"
                elif extended and group=="fixed" and text_of(take("R",r))=="Lånebetalning":
                    it.update(loan_split(it, amount_of(take("S",r))[0], amount_of(take("T",r))[0]),
                              kind="debt_payment", debt=text_of(take("U",r)), debt_file_id=_file_id(info_of("pay_debt", r), "L"))
                elif group == "income":
                    it["kind"] = income_kind(it, "income_kind", r)
                    if lines and len({i["kind"] for i in lines}) == 1:
                        it["kind"] = lines[0]["kind"]  # en samlad post av samma typ
                    it["pay_day"] = income_day(it, r)
                else:
                    it["kind"] = kind_fn(it)
                if not lines:
                    tab_of(it, "tab_"+group, r)
                if group in method_cols:
                    text = text_of(take(method_cols[group], r))
                    if text or group != "review" or not older_methods:
                        read_method(it, text, f"{method_cols[group]}{r}")
                if group == "review" and older_methods and "method" not in it and it["kind"] != "bill":
                    no_method.append(it["ref"])
                if group in DEBIT_COLUMNS:
                    debit_of(DEBIT_COLUMNS[group], r, it)
                if amt and r in lay["extra"].get(group, ()):
                    # osäkert om raden är en post eller en summa, eller om arbetsbokens summa har missat den
                    asked = next((f for f in flags if f["id"] == it.get("flag")), None)
                    if asked:
                        flags.remove(asked)
                    kinds = asked["options"] if asked else [
                        {"value": it["kind"], "label": "Importera som " + KIND_LABEL[it["kind"]].lower()}]
                    it["flag"] = flag("extra_row", sname, val_ci["ref"],
                                      f"Blad {sname} {val_ci['ref']}: '{it['label']}' ({money.fmt(amt)}) ingår inte i "
                                      f"någon hittad summa för {FIELD_NAME[group]}. Välj hur raden ska läsas.",
                                      [{"value": STOP, "label": "Välj… (stoppar importen)"}, *kinds,
                                       {"value": "ignore", "label": "Importera inte (t.ex. en summa)"}], STOP)
                if broken:
                    it["empty_flag"] = flag(
                        "unknown_value", sname, val_ci["ref"], f"Blad {sname} {val_ci['ref']}: beloppet för '{it['label']}' är okänt. "
                        + unreadable(val_ci, err),
                        [{"value": STOP, "label": "Välj… (stoppar importen)"},
                         {"value": "zero", "label": "Importera med 0 kr"}, {"value": "ignore", "label": "Hoppa över raden"},
                         {"value": "skip", "label": f"Hoppa över hela blad {sname}"}], STOP,
                        {"metrics": (["income_total"] if group == "income" else [group, "bills_total"])
                         + ["left", "disposable", "extra"]})
                elif amt is None:
                    # Egen fråga. Posttypen avgörs fortfarande av sitt eget val.
                    it["empty_flag"] = flag("empty_value", sname, val_ci["ref"],
                                      f"Blad {sname} {val_ci['ref']}: '{label}' saknar belopp.",
                                      [{"value": "zero", "label": "Importera med 0 kr"},
                                       {"value": "ignore", "label": "Hoppa över"}], "zero")
                if not label:
                    flag("no_label", sname, val_ci["ref"], f"Blad {sname} {val_ci['ref']}: belopp utan etikett.")
                items.append(it)

        def income_day(it, r):
            """Egen kolumn för utbetalningsdag går före anteckningen. En ändrad synlig dag måste väljas."""
            shown = pay_day_of(it["info"])
            text = info_of("pay_day", r)
            if not text:
                return shown
            day = int(text) if re.fullmatch(r"\d{1,2}", text) and 1 <= int(text) <= 31 else None
            cref = ref(meta["pay_day"], r)
            if day is None:
                flag("pay_day", sname, cref, f"Blad {sname} {cref}: '{text[:40]}' är ingen dag i månaden. Uppgiften används inte.")
                return shown
            if it["info"] == f"{day}:e":
                it["info"] = ""  # exporten visade dagen, det fanns ingen anteckning
            elif shown and shown != day:
                it["day_flag"] = flag("pay_day", sname, cref, f"Blad {sname} {it['ref']} '{it['label']}': utbetalningsdagen "
                                      f"är {day} i {cref} men anteckningen anger {shown}.",
                                      [{"value": str(day), "label": f"Dag {day}"},
                                       {"value": str(shown), "label": f"Dag {shown}"}], str(day))
            return day

        add_rows("income", None)
        add_rows("fixed", lambda it: "bill")
        add_rows("subs", lambda it: "card_sub")

        def autogiro_kind(it):
            if SAVINGS_RE.search(it["label"]):
                # Äldre egna exporter märkte bara sparande. En omärkt rad var då autogiro.
                old = typed and "sav_id" not in meta
                it["flag"] = flag("autogiro_savings", sname, it["ref"],
                                  f"Blad {sname} {it['ref']}: '{it['label']}' ser ut som sparande i autogiro.",
                                  [{"value": "savings_transfer", "label": "Sparöverföring"},
                                   {"value": "autogiro", "label": "Förbrukning (autogiro)"}],
                                  "autogiro" if old else "savings_transfer")
                return "autogiro" if old else "savings_transfer"
            return "autogiro"
        add_rows("autogiro", autogiro_kind)

        def review_kind(it):
            """Föreslår hantering. Reserv och betalningstyp väljs bara när etiketten är tydlig."""
            if extended:
                it["label"] = OWN_LABELS.get(_norm(it["label"]), it["label"])
            row = int(re.sub(r"\D", "", it["ref"]))
            shown = text_of(book.cell(sname, mp["review"]["label"], row))
            hint, rest = reserve_hint(shown, reserves)
            ptype = payment_type(rest)
            known = ptype in ("tax", "lenses")
            expected = (ptype == "tax" and row in lay["tax_rows"]) or (ptype == "lenses" and row in lay["lens_rows"])
            credit = "kreditkort" in shown.lower()
            cls = target = None  # reserv som etiketten anger
            if isinstance(hint, list):
                if len(hint) == 1:
                    target = hint[0]
                    cls = target["purpose"] if target["purpose"] in ("transport", "tax") else "other"
            elif hint == "transport":
                cls = "transport"
            elif known and hint != "both":
                cls = "tax"
            if cls == "tax" and not known:
                cls = target = None  # kontot är känt men inte om det gäller skatt eller linser
            opts = []
            if cls:
                it["account_ref"] = (_account_ref(cls, target["name"], f"K{target['id']}") if target else
                                     main_ref("tax") if cls == "tax" else _account_ref(cls, "", ""))
                it["payment_class"] = ptype if cls == "tax" else None
                names = [a["name"] for a in reserves if a["purpose"] == cls] or [RESERVE_TYPES[cls]]
                name = it["account_ref"]["name"] or (
                    names[0] if len(names) == 1 else f"{RESERVE_TYPES[cls]} (se frågan under Välj konto)")
                what = {"tax": "Fordonsskatt", "lenses": "Linser"}.get(it["payment_class"], "Betalning")
                opts.append({"value": "reserve_payment", "label": f"{what} ur {name}"})
            for a in reserves:
                same = [x for x in reserves if _norm(x["name"]) == _norm(a["name"])]
                title = a["name"] + (f" (nr {a['id']})" if len(same) > 1 else "")
                for value, what in ((("tax", "Fordonsskatt"), ("lenses", "Linser")) if a["purpose"] == "tax"
                                    else (("", "Betalning"),)):
                    option = f"{what} ur {title}"
                    if option not in [o["label"] for o in opts]:
                        opts.append({"value": f"reserve_payment:{a['id']}:{value}", "label": option})
            opts += [{"value": "bill", "label": "Vanlig räkning"},
                     {"value": "card_invoice", "label": "Kreditkortsfaktura (redan bokförda köp)"},
                     {"value": "ignore", "label": "Importera inte"}]
            if credit and hint:
                default, text = STOP, "Etiketten nämner både kreditkort och reserv. Välj hur raden ska läsas."
            elif cls and (hint or expected):
                default = "reserve_payment"
                text = ("Etiketten anger vilken reserv som betalar." if cls != "tax" or target else
                        "Etiketten bekräftar skattebetalning. Förval: betalning ur reserv (belastar inte disponibelt igen)."
                        if ptype == "tax" else "Linser betalas från sparkontot för fordonsskatt och linser.")
            elif hint:
                default, text = STOP, ("Etiketten nämner en reserv men inte tydligt vilket konto "
                                       "och vad betalningen gäller. Välj.")
            elif ptype == "unclear":
                default, text = STOP, "Det framgår inte om raden är fordonsskatt, linser eller en annan skatt. Välj."
            elif credit:
                default, text = "card_invoice", "Etiketten anger kreditkortsfaktura."
            elif ptype == "other":
                default, text = "bill", "Skatten är inte fordonsskatt och tas inte ur reserven. Ska den räknas som räkning?"
            else:
                default, text = "bill", "Granska raden: ska den räknas som räkning?"
            if default == STOP:
                opts.insert(0, {"value": STOP, "label": "Välj… (stoppar importen)"})
            it["flag"] = flag("review", sname, it["ref"], f"Blad {sname} {it['ref']} '{it['label']}' "
                              f"({money.fmt(it['amount'])}): {text}", opts, default,
                              {"reserves": {str(a["id"]): [a["name"], a["purpose"]] for a in reserves}})
            return default if default != STOP else "bill"
        add_rows("review", review_kind)
        for group, col in methods.items():
            for c, r in sorted(sheets[sname]["cells"]):
                if c == col_to_num(col) and (c, r) not in used:
                    method = text_of(take(col, r))
                    if method:
                        flag("method_check", sname, f"{col}{r}", f"Blad {sname} {col}{r}: betalsättet '{method[:40]}' "
                             f"saknar post på samma rad. Kontrollera betalsätten för {FIELD_NAME[group]}.")
        if extended and text_of(book.cell(sname,"W",head))=="Övrig betalning":
            for col in "WXYZ":
                take(col,head)
            for row in sorted(r for c,r in sheets[sname]["cells"] if c==24 and r>head):
                label=text_of(take("W",row))
                amount,err=amount_of(take("X",row))
                typ=text_of(take("Y",row))
                name=text_of(take("Z",row))
                purpose = _custom_purpose(typ)
                if err or amount is None or (not purpose and typ not in EXTRA_TYPES):
                    flag("text_amount",sname,f"X{row}","Kontrollera extra betalning. Belopp eller typ saknas. Raden hoppas över.")
                    continue
                kind="card_invoice" if typ=="Kreditkortsfaktura" else "reserve_payment"
                it=dict(label=label or typ,amount=amount,group="review",ref=f"X{row}",
                        marker="",info="",empty=False,kind=kind,
                        **recurring_of("rec_extra", row, f"X{row}", label or typ, amount))
                if kind=="reserve_payment":
                    cls, payment_class = ("other", None) if purpose else EXTRA_TYPES[typ]
                    it.update(account_ref=_account_ref(cls, name, info_of("pay_account", row), purpose=purpose),
                              payment_class=payment_class)
                if older_methods:
                    no_method.append(it["ref"])
                else:
                    read_method(it, info_of("method_extra", row), ref(meta["method_extra"], row))
                debit_of("debit_extra", row, it)
                items.append(it)
        if no_method:
            flag("method_check", sname, no_method[0], f"Blad {sname} {', '.join(no_method)}: den äldre exporten anger inte "
                 "betalsätt för betalningar ur reserv och kortfakturor. Välj autogiro eller annat betalsätt på posterna efter "
                 "importen om det behövs.")

        if extended and len(methods) < len(METHOD_COLUMNS) and any(
                i["kind"] == "card_invoice" for i in items):
            flag("method_check", sname, f"R{head}",
                 f"Blad {sname} har en kortfaktura men saknar kolumner för betalningssätt. "
                 "Kontrollera vilka köp som betalats med kreditkort. Annars kan köp och faktura räknas dubbelt.")

        debts = []
        spec = mp["debts"]
        for r in _rows(spec):
            if (spec["value"], r) in read:
                continue
            read.add((spec["value"], r))
            lab = text_of(take(spec["label"], r))
            ci = take(spec["value"], r)
            amt, err = amount_of(ci)
            if err:
                flag("text_amount", sname, ci["ref"], f"Blad {sname} {ci['ref']}: {err}.")
                continue
            if info_of("bal_debt", r) == MERGED:
                rows = parts.get(merged_key("skuld", r), [])
                split = [(book.cell(sname, meta["part_amount"], x)["ref"], amount_of(book.cell(sname, meta["part_amount"], x))[0], x)
                         for x in rows] if "part_amount" in meta else []
                if split and all(a is not None for _, a, _ in split) and sum(a for _, a, _ in split) == amt:
                    debts.extend({"ref": cref, "label": info_of("part_label", x), "balance": a,
                                  "file_id": _file_id(info_of("part_debt_id", x), "L")} for cref, a, x in split)
                elif amt is not None:
                    flag("debt_incomplete", sname, ci["ref"], f"Blad {sname} {ci['ref']}: '{lab}' är flera lån som slagits "
                         "ihop i exporten. Saldot importeras inte.", data={"amount": amt})
            elif lab and amt is not None:
                debts.append({"ref": ci["ref"], "label": lab, "balance": amt,
                              "file_id": _file_id(info_of("bal_debt", r), "L")})
            elif lab or amt:
                flag("debt_incomplete", sname, ci["ref"], f"Blad {sname} {ci['ref']}: skuldrad saknar namn eller saldo.",
                     data={"amount": amt})

        # kontrollvärden
        controls = []
        for cref, (label, metric) in CONTROLS.items():
            col, row = lay["controls"][cref]
            if row is None or (col, row) in read:
                continue
            ci = take(col, row)
            take(num_to_col(col_to_num(col) - 1), row)  # etikett till vänster
            amt, err = amount_of(ci)
            controls.append({"ref": ci["ref"], "label": label, "metric": metric, "legacy": amt,
                             "formula": ci["formula"], "computed": ci["computed"], "error": ci["error"] or err})

        # alla celler: formler utan cache, belopp utanför summor, omappade
        skip_cols = {col_to_num(mp["income"]["info"]), col_to_num(mp["fixed"]["marker"]), col_to_num(mp["subs"]["marker"])}
        for (c, r), cell in sorted(sheets[sname]["cells"].items(), key=lambda x: (x[0][1], x[0][0])):
            ci = book.cell(sname, c, r)
            if cell["f"] and cell["v"] is None:
                flag("formula_no_cache", sname, ci["ref"],
                     f"Blad {sname} {ci['ref']}: formeln {cell['f']} saknar sparat resultat. "
                     + (f"Beräknat säkert: {plain(ci['value'])}" if ci["error"] is None else f"Kunde inte beräknas: {ci['error']}"))
            if (c, r) in used:
                continue
            if c in skip_cols and (c, r) not in used:
                if isinstance(ci["value"], (int, float, Decimal)) and c != col_to_num(mp["income"]["info"]):
                    pass
                else:
                    unmapped.append({"sheet": sname, "ref": ci["ref"], "value": str(ci["raw"]), "kind": "symbol"})
                    continue
            val = ci["value"]
            is_num = isinstance(val, (int, float, Decimal)) and not isinstance(val, bool)
            unmapped.append({"sheet": sname, "ref": ci["ref"], "value": str(ci["raw"]),
                             "kind": "amount" if is_num else "text"})
            if is_num and val != 0:
                lv = book.cell(sname, c - 1, r)["value"] if c > 1 else None
                left = lv.strip() if isinstance(lv, str) else ""
                flag("outside_sum", sname, ci["ref"],
                     f"Blad {sname} {ci['ref']}: belopp {money.fmt(money.to_ore(val))} ligger utanför summorna"
                     + (f" (etikett: '{left}')" if left else "") + ".",
                     [{"value": "ignore", "label": "Ignorera"}, {"value": "bill", "label": "Importera som räkning"},
                      {"value": "other_income", "label": "Importera som övrig inkomst"}], "ignore",
                     {"label": left or f"Belopp {ci['ref']}", "amount": money.to_ore(val)})

        # Ett blad utan ett enda angivet belopp är en tom mall. En skriven nolla räknas som underlag.
        mine = flags[first_flag:]
        empty = not (given_fields or debts or any(not i["empty"] for i in items) or any(
            f["type"] in ("outside_sum", "text_amount", "layout", "unknown_value") or f["data"].get("amount") for f in mine))
        if empty:
            flags[first_flag:] = [f for f in mine if f["type"] in ("formula_no_cache", "method_check")]
            flag("empty_month", sname, "A1", f"Blad {sname} saknar angivna belopp och hoppas över.",
                 [{"value": "skip", "label": "Hoppa över bladet"},
                  {"value": "import", "label": "Skapa månaden ändå"}], "skip")
            unsure.pop(sname, None)
        field_links = {k: {"ref": refs[k], "amount": fields[k], "account_ref": main_ref(k),
                           **recurring_of("rec_income", mp[k]["row"], refs[k], ALLOC_LABEL[k], fields[k])} for k in ALLOC_LABEL
                       if k in given_fields and (fields[k] or k == "transport")}
        months.append({"sheet": sname, "month": mnum, "fields": fields, "field_links": field_links,
                       "field_refs": refs, "items": items, "debts": debts, "controls": controls,
                       "given": given_fields, "unknown": unknown, "empty": empty})

    # ÅRS Ekonomi: formler som bara refererar en månad
    if YEAR_SHEET in sheets:
        ys = sheets[YEAR_SHEET]["cells"]
        texts = {}
        for (c, r), cell in ys.items():
            if isinstance(cell["v"], str):
                texts.setdefault(r, []).append((c, cell["v"]))
        for (c, r), cell in sorted(ys.items(), key=lambda x: (x[0][1], x[0][0])):
            if not cell["f"]:
                continue
            msheets = {x[0] for x in references(cell["f"], YEAR_SHEET) if x[0] in MONTH_SHEETS}
            if len(msheets) != 1:
                continue
            row_label = " ".join(v for cc, v in texts.get(r, []) if cc < c)
            if any(re.search(rf"\b{n}\b", row_label, re.I) for n in MONTH_NAMES) or re.fullmatch(r"\s*\d{1,2}\s*", row_label):
                continue
            only = next(iter(msheets))
            flag("year_single_month", YEAR_SHEET, ref(c, r),
                 f"{YEAR_SHEET} {ref(c, r)} ('{row_label.strip() or 'utan etikett'}'): formeln {cell['f']} refererar "
                 f"bara månad {only}. Årssummor räknas i appen från alla tolv månader.",
                 [{"value": "app", "label": "Använd appens årssummering"},
                  {"value": "note", "label": "Behåll som anteckning i underlaget"}], "app")
            if cell["v"] is None:
                flag("formula_no_cache", YEAR_SHEET, ref(c, r), f"{YEAR_SHEET} {ref(c, r)}: formel utan sparat resultat.")

    file_year = _file_year(file_years, filename, sheets)
    if file_year and file_year != year:
        dated = _move_debits(debits, year - file_year)
        flag("year_mismatch", "Filen", "år", f"Filen är en export för {file_year} men du har valt {year}. "
             f"Kontrollera året. Månaderna 1–12 läses in i {year}."
             + (" Dragningsdatum för autogiro flyttas lika många år." if dated else ""),
             [{"value": STOP, "label": "Välj… (stoppar importen)"}, {"value": "accept", "label": f"Ja, läs in i {year}"}],
             STOP, {"file_year": file_year, "year": year})
    if unsure:
        text = "Posterna läses in som återkommande, utom betalningar ur reserv och kortfakturor som blir engångsposter. " \
               "Kontrollera engångsposter innan du kopierar till nästa månad."
        cells = [f"{s}!{c}" for s, refs_ in unsure.items() for c in refs_]
        shown = ", ".join(cells[:10]) + (f" och {len(cells) - 10} till" if len(cells) > 10 else "")
        warnings.append((f"Det framgår inte om dessa poster är återkommande: {shown}. " if any_recurring else
                         "Filen anger inte vilka poster som är återkommande. ") + text)

    if unknown_debits := [f"{s}!{it['ref']}" for s, it in debits if not it["debit_known"]]:
        shown = ", ".join(unknown_debits[:10]) + (
            f" och {len(unknown_debits) - 10} till" if len(unknown_debits) > 10 else "")
        warnings.append(f"Filen anger inte när dessa autogiron dras: {shown}. Äldre exporter saknar uppgiften. De räknas som "
                        "dragna från månadens början. Hade du valt ett datum i KronSynq behöver du ange det på posten igen. "
                        "Datumen finns kvar i en säkerhetskopia av databasen.")

    supplementary = []
    for s in other:
        cells = sheets[s]["cells"]
        supplementary.append({"name": s, "cells": len(cells)})

    preview = {"filename": filename, "sha256": sha, "year": year, "warnings": warnings, "months": months,
               "flags": flags, "unmapped": unmapped, "supplementary": supplementary, "mapping": mapping,
               "file_year": file_year, "duplicate_file": False, "existing_months": []}
    if conn is not None:
        dup = conn.execute("SELECT id, created FROM import_batches WHERE file_sha256=? AND undone=0",
                           (sha,)).fetchone()
        preview["duplicate_file"] = bool(dup)
        if dup:
            preview["duplicate_of"] = {"id": dup["id"], "created": dup["created"]}
        ex = {r["month"]: r["n"] for r in conn.execute(
            "SELECT mo.month, COUNT(i.id) n FROM months mo LEFT JOIN items i ON i.month_id=mo.id "
            "WHERE mo.year=? GROUP BY mo.id", (year,))}
        # En tom månad har ingen historik att skydda och fylls även med valet Hoppa över.
        blank = {r["month"] for r in conn.execute(
            "SELECT month FROM months mo WHERE year=? AND COALESCE(gross,0)=0 AND COALESCE(living_budget,0)=0 "
            "AND COALESCE(note,'')='' AND NOT EXISTS(SELECT 1 FROM items WHERE month_id=mo.id)", (year,))}
        status = _statuses(conn, year)
        done = {r["month"] for r in conn.execute("SELECT id, month FROM months WHERE year=?", (year,))
                if status.get(str(r["id"])) == "done"}
        preview["existing_months"] = [{"month": k, "items": v, "blank": k in blank and k not in done, **({"done": True} if k in done else {})}
                                      for k, v in sorted(ex.items())]
        preview["_statuses"] = status
    preview["_sheets"] = sheets
    _set_link_keys(preview)
    preview["merge_plan"], preview["_links"], preview["_existing"], preview["_pairs"] = [], None, {}, {}
    if conn is not None:
        links = preview["_links"] = _link_plan(conn, preview)
        for x in links.values():
            if x["flag"]:
                flags.append(x["flag"])
        preview["merge_plan"] = _preview_merge(conn, preview, flag, links)
        _preview_fields(conn, preview, flag)
        _preview_replace(conn, preview, flag, links)
    _attach_comparison(preview, {f["id"]: f["default"] for f in flags})
    preview["counts"] = {
        "months": sum(not m["empty"] for m in months), "items": sum(len(m["items"]) for m in months if not m["empty"]),
        "flags": len(flags), "unmapped": len(unmapped), "supplementary": len(supplementary),
    }
    held = {x["month"] for x in preview["existing_months"] if not x["blank"]}
    planned = [m["proposal"]["planned"] for m in months if m["month"] not in held]
    preview["counts"]["allocations"] = sum(x["allocations"] for x in planned)
    preview["counts"]["expected"] = sum(x["total"] for x in planned)  # befintliga månader hoppas över som förval
    return preview


def _resolve_items(month, decisions):
    """Tillämpar användarens val. Returnerar lista med (kind, item)."""
    out = []
    for it in month["items"]:
        kind = it["kind"]
        fid = it.get("flag")
        if it.get("role") and (it["role"] == "total") != (decisions.get(it["merged_flag"]) == "total"):
            continue  # antingen samlingsraden eller dess delposter
        if decisions.get(it.get("empty_flag")) == "ignore" or decisions.get(it.get("own_flag")) == "ignore":
            continue
        if fid:
            choice = decisions.get(fid)
            if choice and choice != STOP:
                if choice == "ignore":
                    continue
                kind, _, account = choice.partition(":")
                if account:  # uttryckligt valt reservkonto
                    aid, _, ptype = account.partition(":")
                    it = {**it, "kind": kind, "account_id": int(aid), "payment_class": ptype or None,
                          "account_ref": None, "link": None}
                elif kind != it["kind"]:
                    it = {**it, "kind": kind}
                    if kind != "reserve_payment":
                        it.update(account_ref=None, link=None)
        if kind == "bill" and it.get("account_ref"):
            it = {**it, "account_ref": None, "link": None}  # den möjliga reserven valdes inte
        if kind != "reserve_payment" and it.get("payment_class"):
            it = {**it, "payment_class": None}
        out.append((kind, it))
    return out


def _left_out(preview, m, decisions):
    """Bladet är en tom mall eller har valts bort på grund av ett okänt värde."""
    if m["empty"]:
        return decisions.get(f"empty_month:{m['sheet']}:A1") != "import"
    return any(decisions.get(f["id"], f["default"]) == "skip" for f in preview["flags"]
               if f["type"] == "unknown_value" and f["sheet"] == m["sheet"])


def _blocking(preview, m, decisions, merge, kept):
    """Obesvarade frågor på bladet som stoppar importen. kept är rader där appens version behålls."""
    out = []
    for f in preview["flags"]:
        if (f["sheet"] != m["sheet"] or decisions.get(f["id"], f["default"]) != STOP
                or f["type"] in ("merge_conflict", *LINK_FLAGS, *CONFIRM_FLAGS)):
            continue
        if f["type"] == "merge_field" and not merge:
            continue
        if f["type"] == "unknown_value" and merge and f["data"].get("field") in dict(MONTH_FIELDS):
            continue  # appens bruttolön och levnadsbudget behålls
        if f["type"] in ROW_FLAGS and f["ref"] in kept:
            continue
        if f["type"] == "merged_row" and set(f["data"]["parts"]) <= kept:
            continue
        out.append(f)
    return out


def _month_value(preview, m, key, decisions, current=0):
    """Bruttolön eller levnadsbudget som skrivs vid ny eller ersatt månad."""
    return current if decisions.get(m["unknown"].get(key)) == "keep" else m["fields"][key]


def _recurring_value(kind, it, decisions):
    """Filens uppgift om återkommande går före grundregeln för posttypen."""
    choice = decisions.get(it.get("rec_flag"))
    if choice in ("0", "1"):
        return int(choice)
    if it.get("recurring") is not None:
        return it["recurring"]
    return 0 if kind in ("reserve_payment", "card_invoice") else 1


def _method_value(kind, it):
    method = it.get("method")
    return method if method is not None else "autogiro" if kind in ("autogiro", "savings_transfer") else ""


def _move_debits(debits, years):
    """Flyttar dragningsdatumen när filen läses in i ett annat år. Returnerar om något datum fanns."""
    dated = [it for _, it in debits if it.get("due")]
    for it in dated:
        it["due"], it["anchor"] = move_years(it["due"], it["anchor"], years)
    return bool(dated)


def _debit_value(kind, it):
    """(dragningsdatum, ursprunglig dag). Datumet gäller bara så länge posten fortfarande dras automatiskt."""
    if not it.get("due") or not direct_debit({"kind": kind, "method": _method_value(kind, it)}):
        return None, None
    return it["due"], it["anchor"]


def _day_value(it, decisions):
    day = decisions.get(it.get("day_flag")) or it.get("pay_day")
    return int(day) if day else None


def _written(preview, m, decisions, resolved):
    """Posterna som en ersättning skulle skriva, i en form som går att jämföra med appens rader."""
    links = preview["_links"] or {}

    def target(it, kind):
        if it.get("account_id"):
            return f"account:{it['account_id']}"
        link = links.get(it.get("link")) if kind == it.get("kind", kind) else None
        if not link:
            return None
        return decisions.get(link["flag"]["id"], link["flag"]["default"]) if link["flag"] else link["target"]

    out = []
    for kind, it in resolved:
        out.append({"ref": it["ref"], "kind": kind, "label": it["label"], "budget": it["amount"], "note": it["info"],
                    "marker": it["marker"], "category": CATEGORY.get(it["group"], ""), "pay_day": _day_value(it, decisions),
                    "method": _method_value(kind, it), "payment_group": it.get("payment_group"), "recurring": _recurring_value(kind, it, decisions),
                    "target": target(it, kind), "amort": it.get("amort"), "interest": it.get("interest"),
                    "payment_class": it.get("payment_class"), "due_date": _debit_value(kind, it)[0]})
    blank = {"note": "", "marker": "", "category": "", "pay_day": None, "method": "", "target": None, "amort": None,
             "interest": None, "payment_class": None, "due_date": None}
    for key, x in m["field_links"].items():
        out.append({**blank, "ref": x["ref"], "kind": "reserve_alloc", "label": ALLOC_LABEL[key], "budget": x["amount"],
                    "recurring": _recurring_value("reserve_alloc", x, decisions), "target": target(x, "reserve_alloc")})
    for f in preview["flags"]:
        if f["type"] == "outside_sum" and f["sheet"] == m["sheet"]:
            choice = decisions.get(f["id"], f["default"])
            if choice in ("bill", "other_income"):
                out.append({**blank, "ref": f["ref"], "kind": choice, "label": f["data"]["label"],
                            "budget": f["data"]["amount"], "recurring": 0})
    return out


def _lost_details(old, new):
    """Uppgifter på appens post som ändras eller försvinner. new är None när hela posten försvinner."""
    out, gone = [], new is None
    new = new or {}

    def lost(text, key=None, show=str):
        value = new.get(key) if key else None
        out.append(text if gone else f"{text} försvinner" if value in (None, "") else f"{text} blir {show(value)}")

    if not gone:
        for key, what, show in (("label", "Namn", str), ("kind", "Typ", KIND_LABEL.get), ("budget", "Budget", money.fmt)):
            if old[key] != new[key]:
                lost(f"{what} {show(old[key])}", key, show)
        if bool(old["recurring"]) != bool(new["recurring"]):
            out.append("Återkommande post blir engångspost" if old["recurring"] else "Engångspost blir återkommande")
    if old["actual"] is not None:
        lost(f"Utfall {money.fmt(old['actual'])}")
    if old["paid"]:
        lost("Betalmarkeringen")
    for key, what in (("note", "Anteckningen"), ("marker", "Symbolen"), ("category", "Kategorin"), ("method", "Betalsättet"),
                      ("payment_group", "Fliknamnet"), ("pay_day", "Utbetalningsdagen")):
        if old[key] and old[key] != new.get(key):
            lost(f"{what} '{old[key]}'", key, lambda v: f"'{v}'")
    if old["due_date"] and old["due_date"] != new.get("due_date"):
        lost(f"Datumet {old['due_date']}", "due_date")
    elif new.get("due_date") and not old["due_date"]:
        out.append(f"Datumet {new['due_date']} läggs till")
    for key, prefix, what in (("account", "account", "Kontot"), ("debt", "debt", "Lånet")):
        if old[key] and (gone or new["target"] != f"{prefix}:{old[key + '_id']}"):
            lost(f"{what} {old[key]}")
    if (old["amort"] is not None or old["interest"] is not None) and (old["amort"], old["interest"]) != (
            new.get("amort"), new.get("interest")):
        lost(f"Amortering {money.fmt(old['amort'])} och ränta {money.fmt(old['interest'])}")
    if old["sub"]:
        lost(f"Betalningsschemat {old['sub']}")
    if old["orig_currency"] not in (None, "", "SEK") or old["budget_fx"] or old["actual_fx"]:
        lost("Valutaunderlaget")
    if not gone and old["payment_class"] and new["kind"] == old["kind"] == "reserve_payment" and new["payment_class"] and (
            old["payment_class"] != new["payment_class"]):
        out.append("Betalningen byter mellan fordonsskatt och linser")
    return out


def _replace_diff(preview, m, decisions, resolved):
    """Allt i appens månad som ändras eller försvinner med Ersätt. Läser bara förhandsgranskningens underlag."""
    now = preview["_existing"].get(m["month"])
    if not now:
        return None
    rows, pairs = {r["id"]: r for r in now["rows"]}, preview["_pairs"].get(m["month"], {})
    out = {"removed": [], "changed": [], "added": [], "month": [], "losses": 0}

    def show(r, details):
        return {"label": r["label"] or KIND_LABEL.get(r["kind"], ""), "kind": r["kind"], "amount": r["budget"], "details": details}
    for new in _written(preview, m, decisions, resolved):
        old = next((rows.pop(i) for i in pairs.get(new["ref"], ()) if i in rows), None)
        if old is None:
            out["added"].append(show(new, []))
        elif details := _lost_details(old, new):
            out["changed"].append(show(old, details))
    out["removed"] = [show(r, _lost_details(r, None)) for r in rows.values()]
    for (key, col), what in zip(MONTH_FIELDS, ("Bruttolön", "Levnadsbudget")):
        new = _month_value(preview, m, key, decisions, now[col])
        if now[col] and new != now[col]:
            out["month"].append(f"{what} {money.fmt(now[col])} blir {money.fmt(new)}")
    links = preview["_links"] or {}
    for d in m["debts"]:
        link = links.get(d.get("link"))
        value = link and (decisions.get(link["flag"]["id"], link["flag"]["default"]) if link["flag"] else link["target"])
        old = now["balances"].get(value)
        if old and old[1] != d["balance"]:
            out["month"].append(f"Skuldsaldo {old[0]} {money.fmt(old[1])} blir {money.fmt(d['balance'])}")
    if now["done"]:
        out["month"].append("Statusen Klar tas bort. Granska månaden och markera den på nytt")
    out["losses"] = len(out["removed"]) + len(out["changed"]) + len(out["month"])
    return out


def _planned(preview, m, decisions):
    """Vad commit() skulle skriva för månaden med aktuella val. Läser bara.

    rows är raderna på bladet, removed de som valts bort, allocations avsättningarna i C22 och C23 och outside valda
    belopp utanför summorna. total gäller en ny eller ersatt månad och merge en sammanfogad. open och open_merge är
    frågor som skulle stoppa importen.
    """
    out = {"rows": 0, "removed": 0, "allocations": 0, "outside": 0, "debts": 0, "total": 0, "merge": 0,
           "open": [], "open_merge": [], "replace": None}
    if _left_out(preview, m, decisions):
        return out
    resolved = _resolve_items(m, decisions)
    outside = [f["ref"] for f in preview["flags"] if f["type"] == "outside_sum" and f["sheet"] == m["sheet"]
               and decisions.get(f["id"], f["default"]) in ("bill", "other_income")]
    refs = [it["ref"] for _, it in resolved] + [x["ref"] for x in m["field_links"].values()] + outside
    status = {r["ref"]: r["status"] for p in preview["merge_plan"] if p["month"] == m["month"] for r in p["rows"]}

    def answer(cref):
        return decisions.get(f"merge_conflict:{m['sheet']}:{cref}")

    def adds(cref):
        return status.get(cref, "new") == "new" or (status[cref] == "conflict" and answer(cref) == "add")

    def open_choices(merge):
        links = preview["_links"] or {}
        rows = [*m["debts"], *(it for kind, it in resolved if kind == it["kind"] and (not merge or adds(it["ref"]))),
                *(x for x in m["field_links"].values() if not merge or adds(x["ref"]))]
        found = [links[x["link"]]["flag"]["id"] for x in rows
                 if x.get("link") in links and (q := links[x["link"]]["flag"])
                 and decisions.get(q["id"], q["default"]) == STOP]
        kept = {r for r, st in status.items() if merge and (st == "same" or (st == "conflict" and answer(r) == "skip"))}
        found += [f["id"] for f in _blocking(preview, m, decisions, merge, kept)]
        if merge:
            active = {*refs, *(m["field_refs"][k] for k in ALLOC_LABEL if k in m["given"])}
            found += [f"merge_conflict:{m['sheet']}:{r}" for r, st in status.items()
                      if st == "conflict" and r in active and answer(r) not in ("add", "skip")]
        return list(dict.fromkeys(found))

    out.update(rows=len(m["items"]), removed=len(m["items"]) - len(resolved), allocations=len(m["field_links"]),
               outside=len(outside), debts=len(m["debts"]), total=len(refs), merge=sum(adds(r) for r in refs),
               open=open_choices(False), open_merge=open_choices(True), replace=_replace_diff(preview, m, decisions, resolved))
    return out


def _attach_comparison(preview, decisions):
    """Äldre kalkyl och förslag sida vid sida per månad."""
    accounts = {1: {"purpose": "transport"}, 2: {"purpose": "tax"}}
    for m in preview["months"]:
        items = []
        for kind, it in _resolve_items(m, decisions):
            items.append({"kind": kind, "budget": it["amount"], "actual": None, "paid": 0, "account_id": None,
                          "label": it["label"]})
        items.append({"kind": "reserve_alloc", "budget": m["fields"]["transport"], "actual": None, "paid": 0,
                      "account_id": 1, "label": "Transport"})
        items.append({"kind": "reserve_alloc", "budget": m["fields"]["tax"], "actual": None, "paid": 0,
                      "account_id": 2, "label": "Skattereserv"})
        extra = []
        for f in preview["flags"]:
            if f["type"] == "outside_sum" and f["sheet"] == m["sheet"]:
                ch = decisions.get(f["id"], f["default"])
                if ch in ("bill", "other_income"):
                    extra.append({"kind": ch, "budget": f["data"]["amount"], "actual": None, "paid": 0,
                                  "account_id": None, "label": f["data"]["label"]})
        existing = preview["_existing"].get(m["month"], {})
        fields = {col: _month_value(preview, m, key, decisions, existing.get(col, 0)) for key, col in MONTH_FIELDS}
        s = summarize(fields, items + extra,
                      accounts)
        # En summa med ett okänt belopp är också okänd.
        hidden = {x for f in preview["flags"] if f["type"] == "unknown_value" and f["sheet"] == m["sheet"]
                  and decisions.get(f["id"], f["default"]) == STOP for x in f["data"]["metrics"]}
        comp = []
        for c in m["controls"]:
            if c["metric"] in ("fixed", "subs", "autogiro"):
                prop = s["bills"][c["metric"]]
            elif c["metric"]:
                prop = s[c["metric"]]
            else:
                prop = None
            if c["metric"] in hidden:
                prop = None
            diff = None if (prop is None or c["legacy"] is None) else prop - c["legacy"]
            note = ""
            if diff:
                if c["metric"] in ("bills_total", "fixed", "left", "disposable", "extra") and any(
                        k in ("reserve_payment", "card_invoice") for k, _ in _resolve_items(m, decisions)):
                    note = "Äldre kalkyl räknar betalning ur reserv/kreditkortsfaktura som räkning – dubbelbelastning."
                else:
                    note = "Avvikelse mellan sparad summa och beräknade poster."
            if c["metric"] in hidden:
                note = "Okänt tills det saknade värdet är utrett."
            comp.append({**c, "proposal": prop, "diff": diff, "note": note})
        m["comparison"] = comp
        m["proposal"] = {k: None if k in hidden else s[k] for k in ("income_total", "bills_total", "left", "disposable", "extra")}
        m["proposal"]["planned"] = _planned(preview, m, decisions)


def public_preview(p):
    return {k: v for k, v in p.items() if not k.startswith("_")}


# ---------- genomförande ----------

def _norm(label):
    return re.sub(r"\s+", " ", clean_text(label or "").strip().lower())


def _match(label):
    """Namn för jämförelse vid återimport. Egna exporters fasta etiketter räknas som samma post."""
    return _norm(OWN_LABELS.get(_norm(label), label))


# ---------- lån och konton ----------
#
# Varje lån och konto i filen får en nyckel. Kopplingen avgörs en gång per nyckel med namn och, i egna exporter,
# nummer. Säkra träffar används direkt. Övriga blir en fråga i förhandsgranskningen. Samma beräkning görs om vid
# genomförandet, så att en ändring i appen däremellan aldrig ger en annan koppling än den som visades.

def _file_id(text, prefix):
    m = re.fullmatch(prefix + r"(\d{1,12})", text or "")
    return int(m.group(1)) if m else None


def _custom_purpose(value):
    prefix = RESERVE_TYPES["other"] + " · "
    if (value or "").startswith(prefix):
        label = value[len(prefix):].strip()
        if 1 <= len(label) <= 60:
            return "other:" + label
    return None


def _account_ref(cls, name, fid, kind="", purpose=None):
    """name=None betyder att filen bara har en summa utan uppgift om konto."""
    return {"cls": cls, "name": name, "id": _file_id(fid, "K"), "kind": kind, "purpose": purpose}


def _set_link_keys(preview):
    same = {}
    for m in preview["months"]:
        counts = {}
        for d in m["debts"]:
            counts.setdefault((_norm(d["label"]), d["file_id"]), []).append(d)
        for (name, fid), rows in counts.items():
            for n, d in enumerate(rows, 1):
                d["link"] = ("loan", name, fid, len(rows), n)
            same[name, fid] = max(same.get((name, fid), 0), len(rows))
    for m in preview["months"]:
        for it in m["items"]:
            if it.get("debt"):
                key = (_norm(it["debt"]), it["debt_file_id"])
                # en betalning till ett namn som förekommer flera gånger får en egen fråga
                it["link"] = ("loan", *key, 1, 1) if same.get(key, 1) == 1 else ("loan", *key, 0, 0)
        for it in [*m["items"], *m["field_links"].values()]:
            if it.get("account_ref"):
                a = it["account_ref"]
                it["link"] = ("account", a["cls"], None if a["name"] is None else _norm(a["name"]), a["id"])


def _unique_name(name, taken):
    """Ett ledigt namn. Kontots eller lånets namn rymmer högst 80 tecken."""
    base = name = clean_text(name).strip()[:80] or "Utan namn"
    n = 1
    while _norm(name) in taken:
        n += 1
        name = f"{base[:74]} ({n})"
    taken.add(_norm(name))
    return name


def _candidates(rows, name, fid):
    """Returnerar (säker eller föreslagen rad, om den är säker, förklaring, om filens nummer bekräftar)."""
    same = [r for r in rows if _norm(r["name"]) == _norm(name)]
    active = [r for r in same if not r["archived"]]
    hit = next((r for r in same if r["id"] == fid), None)
    renamed = next((r for r in rows if r["id"] == fid and r not in same), None)
    if hit:
        return (None, False, "är arkiverat i appen", False) if hit["archived"] else (hit, True, "", True)
    if len(active) > 1:
        return None, False, "finns flera gånger i appen", False
    if active:
        if renamed:
            return active[0], False, f"har samma namn men numret i filen hör till '{renamed['name']}' i appen", False
        return active[0], True, "", False
    if same:
        return None, False, "är arkiverat i appen", False
    if renamed:
        return None, False, f"finns inte i appen. Numret i filen hör till '{renamed['name']}', som kan ha bytt namn", False
    return None, True, "", False


def _link_plan(conn, preview):
    """{nyckel: {target, flag}}. target är debt:ID, account:ID, new:NAMN, none eller None (måste väljas)."""
    uses = {}
    for m in preview["months"]:
        for x in [*m["debts"], *m["items"], *m["field_links"].values()]:
            if x.get("link"):
                uses.setdefault(x["link"], []).append((m["sheet"], x))
    plan = {}

    def ask(key, kind, text, options, default):
        sheet, first = uses[key][0]
        cells = [f"{s}!{x['ref']}" for s, x in uses[key]]
        where = ", ".join(cells[:3]) + (f" och {len(cells) - 3} till" if len(cells) > 3 else "")
        options = [{"value": v, "label": lab} for v, lab in options]
        if default is None:
            options.insert(0, {"value": STOP, "label": "Välj… (stoppar importen)"})
        amount = money.fmt(first["balance"] if "balance" in first else first["amount"])
        plan[key]["flag"] = {"id": f"{kind}:{sheet}:{first['ref']}", "type": kind, "sheet": sheet, "ref": first["ref"],
                             "text": f"{text} Gäller {where} (första beloppet {amount}).", "options": options,
                             "default": STOP if default is None else default,
                             "data": {"months": sorted({int(s) for s, _ in uses[key]})}}

    def decide(keys, rows, prefix, name_of, scope):
        """Föreslår koppling för en grupp nycklar som delar uppsättning av lån eller konton."""
        found = {k: _candidates(rows, name_of(k), k[2] if prefix == "debt" else k[3]) for k in keys}
        # Två olika rader i filen får aldrig hamna på samma lån eller konto utan ett aktivt val.
        owners = {}
        for k, (row, _, _, exact) in found.items():
            if row:
                owners.setdefault(row["id"], []).append(k)
        for shared in owners.values():
            if len(shared) > 1:
                for k in shared:
                    if not found[k][3] and k[-2:] != (0, 0):
                        found[k] = (None, False, "delar namn med en annan rad i filen", False)
        names = {}
        for k in keys:
            names.setdefault(_norm(name_of(k)), []).append(k)
        taken = {_norm(r["name"]) for r in rows if not r["archived"]}
        for group in names.values():
            nameless = [k for k in group if prefix == "debt" and k[2] is None]
            double = [k for k in nameless if k[3] != 1]
            fresh = {}
            for k in group:
                if k not in nameless:
                    fresh[k] = [_unique_name(name_of(k), taken)]
            if nameless:
                count = max([1, *(k[3] for k in nameless)])
                shared = [_unique_name(name_of(nameless[0]) + (f" ({n})" if count > 1 else ""), taken)
                          for n in range(1, count + 1)]
                fresh.update({k: shared for k in nameless})
            for k in group:
                row, sure, why, _ = found[k]
                if double and k in nameless:
                    row, sure, why = None, False, "finns på flera rader i filen"
                target = f"{prefix}:{row['id']}" if row else f"new:{fresh[k][0]}" if sure else None
                plan[k] = {"target": target, "flag": None, "name": name_of(k), "scope": scope(k)}
                yield k, sure, why, fresh[k], target

    def choices(rows, prefix, name, text):
        near = [r for r in rows if not r["archived"]]
        near.sort(key=lambda r: (_norm(r["name"]) != _norm(name), r["archived"], r["id"]))
        return [(f"{prefix}:{r['id']}", text(r)) for r in near]

    debts = [dict(r, archived=archived_in_year(conn, r, preview["year"], debt=True))
             for r in conn.execute("SELECT * FROM debts ORDER BY id")]
    last = {r["debt_id"]: r["balance"] for r in conn.execute("SELECT * FROM debt_balances ORDER BY year, month")}

    def debt_text(r):
        text = f"Lånet {r['name']} (nr {r['id']}"
        if r["id"] in last:
            text += f", senast avläst {money.fmt(last[r['id']])}"
        return text + (", arkiverat och visas inte i årsvyn)" if r["archived"] else ")")

    def loan_name(k):
        x = uses[k][0][1]
        return x["label"] if "balance" in x else x["debt"]

    loans = [k for k in uses if k[0] == "loan"]
    for k, sure, why, fresh, target in decide(loans, debts, "debt", loan_name, lambda k: "loan"):
        if sure:
            continue
        options = [(f"new:{n}", f"Skapa nytt lån '{n}'") for n in fresh] + choices(debts, "debt", loan_name(k), debt_text)
        options.append(("none", "Importera utan koppling, skuldsaldo hoppas över"))
        pos = f" Rad {k[4]} av {k[3]} med samma namn." if k[3] > 1 else ""
        ask(k, "loan_link", f"Lånet '{loan_name(k)}' {why}.{pos} Välj vilket lån uppgifterna gäller.", options, target)

    accounts = [dict(r, archived=archived_in_year(conn, r, preview["year"]))
                for r in conn.execute("SELECT * FROM accounts ORDER BY id")]
    payroll = payroll_id(conn, preview["year"], accounts_by_id(conn))

    def ask_bank(key, name, why, fresh, target, rows, text):
        """Sparande till ett bankkonto. Lönekontot kan aldrig ta emot det, eftersom pengarna redan ligger där."""
        options = [(f"new:{fresh}", f"Skapa nytt konto '{fresh}'")]
        question = f"Kontot '{name}' {why or 'finns inte i appen'}."
        if target == f"account:{payroll}":
            target, options = None, []
            question = f"Sparandet går till lönekontot '{name}'. Pengarna ligger redan där, så inget flyttas."
        elif payroll is None:
            if not (target or "").startswith("account:"):
                target = None
            options = []
            question += (f" {preview['year']} saknar lönekonto. Ett nytt bankkonto skulle bli lönekonto och ta emot "
                         "sitt eget sparande.")
        elif any(_norm(a["name"]) == _norm(name) and a["id"] == payroll for a in accounts):
            question += " Lönekontot kan inte ta emot sparande."
        saving = [a for a in accounts if a["kind"] in ("savings", "child_savings")]
        options += choices(rows + saving, "account", name, text)
        options += [("ignore", "Importera inte sparandet (inget flyttas)"),
                    ("none", "Importera utan konto (räknas som sparande och minskar lönekontot)")]
        plan[key]["target"] = target
        ask(key, "account_link", f"{question} Välj ett annat konto eller importera inte sparandet.", options, target)
        for _, x in uses[key]:
            x["own_flag"] = plan[key]["flag"]["id"]

    for cls in ("bank", "savings", "isk", "other", "transport", "tax"):
        if cls == "bank":
            rows = [a for a in accounts if a["kind"] == "bank"]
        elif cls in ("savings", "isk"):
            rows = [a for a in accounts if a["kind"] in ("savings", "child_savings")
                    and (a["purpose"] == "isk") == (cls == "isk")]
        else:
            rows = [a for a in accounts if a["kind"] == "reserve" and
                    (a["purpose"] if a["purpose"] in ("transport", "tax") else "other") == cls]
        active = [a for a in rows if not a["archived"]]
        keys = [k for k in uses if k[0] == "account" and k[1] == cls]

        def account_name(k):
            return uses[k][0][1]["account_ref"]["name"] or ""

        def account_text(a):
            return f"Kontot {a['name']} (nr {a['id']}" + (", arkiverat)" if a["archived"] else ")")

        # Sparande kan aldrig gå till lönekontot, där pengarna redan ligger.
        allowed = [a for a in rows if a["id"] != payroll]

        for k in [k for k in keys if not k[2]]:
            plan[k] = {"target": "none", "flag": None, "name": "", "scope": cls}
            options = choices(allowed, "account", "Övriga reserver", account_text)
            if k[2] is None:  # äldre fil med en enda summa för alla reserver
                named = [a for a in active if _norm(a["name"]) == "övriga reserver"]
                options.insert(0, ("new:Övriga reserver", "Skapa kontot Övriga reserver"))
                if not active:
                    plan[k]["target"] = "new:Övriga reserver"
                    continue
                if len(active) == 1:
                    plan[k]["target"] = f"account:{active[0]['id']}"
                    if named:
                        continue
                else:
                    plan[k]["target"] = None
                text = "Filen har bara en summa för övriga reserver och anger inte vilka konton den gäller."
            elif cls in ("transport", "tax") and len(active) == 1:
                plan[k]["target"] = f"account:{active[0]['id']}"
                continue
            else:
                text = "Raden saknar reservkonto i filen."
                if len(active) > 1:
                    text += f" Det finns flera reserver av typen {RESERVE_TYPES.get(cls, 'sparkonto')}."
            if cls in ("savings", "bank", "isk"):
                options.append(("none", "Importera utan konto"))
            elif plan[k]["target"] == "none":
                plan[k]["target"] = None
                name = _unique_name(RESERVE_TYPES[cls], {_norm(a["name"]) for a in rows})
                options.insert(0, (f"new:{name}", f"Skapa ny reserv '{name}'"))
            ask(k, "account_link", f"{text} Välj konto.", options, plan[k]["target"])

        keys = [k for k in keys if k[2]]
        for k, sure, why, fresh, target in decide(keys, rows, "account", account_name, lambda k: cls):
            plan[k]["kind"] = uses[k][0][1]["account_ref"]["kind"]
            if cls == "other":
                purposes = {it["account_ref"].get("purpose") for _, it in uses[k]} - {None}
                if len(purposes) == 1:
                    plan[k]["purpose"] = purposes.pop()
            if cls == "bank" and (not sure or target == f"account:{payroll}" or target.startswith("new:")):
                ask_bank(k, account_name(k), why, fresh[0], target, allowed, account_text)
                continue
            new = [(f"new:{fresh[0]}", f"Skapa nytt konto '{fresh[0]}'")]
            if sure and target.startswith("new:"):
                why = "finns inte i appen"
                if active and any(x["account_ref"].get("main") for _, x in uses[k]):
                    # Bladets egna celler gällde alltid huvudreserven. Skapa inte en till utan ett aktivt val.
                    target = plan[k]["target"] = f"account:{active[0]['id']}" if len(active) == 1 else None
            elif sure:
                continue
            options = new + choices(rows, "account", account_name(k), account_text)
            if cls in ("savings", "isk"):
                options.append(("none", "Importera utan konto"))
            ask(k, "account_link", f"Kontot '{account_name(k)}' {why}. Välj vilket konto uppgifterna gäller.", options, target)
    return plan


def _choice(link, decisions):
    """Vald koppling eller None om frågan är obesvarad."""
    if not link["flag"]:
        return link["target"]
    value = decisions.get(link["flag"]["id"], link["flag"]["default"])
    if value == STOP:
        return None
    if value not in {o["value"] for o in link["flag"]["options"]}:
        raise ImportFailure("Lån eller konton har ändrats efter förhandsgranskningen. Läs in filen igen.")
    return value


def _lost_links(conn, m, month_id, resolved, targets):
    """Kopplingar på månadens poster som filen inte återskapar om månaden ersätts. targets: {nyckel: koppling}."""
    kept = {("reserve_alloc", targets.get(x["link"])) for x in m["field_links"].values()}
    for kind, it in resolved:
        if it.get("link") and kind == it["kind"]:
            kept.add((kind, targets.get(it["link"])))
        elif it.get("account_id"):
            kept.add((kind, f"account:{it['account_id']}"))
    def same_debit(x, due):
        return x["kind"], payment_class(x) if x["kind"] == "reserve_payment" else _match(x["label"]), due
    dated = {same_debit({**it, "kind": kind}, _debit_value(kind, it)[0]) for kind, it in resolved}
    lost = {}
    for r in conn.execute(
            "SELECT i.kind, i.label, i.method, i.due_date, i.payment_class, i.account_id, i.debt_id, a.name account, d.name debt, s.name sub FROM items i "
            "LEFT JOIN accounts a ON a.id=i.account_id LEFT JOIN debts d ON d.id=i.debt_id "
            "LEFT JOIN subscriptions s ON s.id=i.subscription_id WHERE i.month_id=? ORDER BY i.id", (month_id,)):
        if r["due_date"] and direct_debit(dict(r)) and same_debit(dict(r), r["due_date"]) not in dated:
            lost[f"dragningsdatum {r['due_date']} för '{r['label']}'"] = 1
        if r["account"] and (r["kind"], f"account:{r['account_id']}") not in kept:
            lost[f"'{r['label']}' till kontot {r['account']}"] = 1
        if r["debt"] and (r["kind"], f"debt:{r['debt_id']}") not in kept:
            lost[f"'{r['label']}' till lånet {r['debt']}"] = 1
        if r["sub"]:
            lost[f"'{r['label']}' till betalningsschemat {r['sub']}"] = 1
    return list(lost)


def _preview_fields(conn, preview, flag):
    """Visar före Sammanfoga om filens bruttolön eller levnadsbudget skiljer sig från appens."""
    blank = {x["month"] for x in preview["existing_months"] if x["blank"]}
    for m in preview["months"]:
        ex = conn.execute("SELECT * FROM months WHERE year=? AND month=?", (preview["year"], m["month"])).fetchone()
        if not ex:
            continue
        for key, col in MONTH_FIELDS:
            now, new = ex[col] or 0, m["fields"][key]
            if key in m["unknown"]:
                question = next(f for f in preview["flags"] if f["id"] == m["unknown"][key])
                question["options"].insert(2, {"value": "keep", "label": f"Behåll {money.fmt(now)} från KronSynq"})
            if key not in m["given"] or now == new or m["empty"] or m["month"] in blank:
                continue
            text = f"Blad {m['sheet']} {m['field_refs'][key]}: {FIELD_NAME[key]} är {money.fmt(now)} i KronSynq och {money.fmt(new)} i filen."
            options = [{"value": "keep", "label": f"Behåll {money.fmt(now)}"}, {"value": "file", "label": f"Använd {money.fmt(new)}"}]
            if not now:
                text += " Nollan kan vara avsiktlig eller betyda att uppgiften saknas."
                options.insert(0, {"value": STOP, "label": "Välj… (stoppar sammanfogning)"})
            flag("merge_field", m["sheet"], m["field_refs"][key], text, options, "keep" if now else STOP,
                 {"month": m["month"], "field": key})


def _loss_summary(diff):
    return f"{len(diff['removed'])} {'post' if len(diff['removed']) == 1 else 'poster'} försvinner och {len(diff['changed'])} ändras"


def _preview_replace(conn, preview, flag, links):
    """Visar före Ersätt vad i månaden som ändras eller försvinner."""
    defaults = {f["id"]: f["default"] for f in preview["flags"]}
    for m in preview["months"]:
        ex = conn.execute("SELECT * FROM months WHERE year=? AND month=?", (preview["year"], m["month"])).fetchone()
        if not ex or m["empty"]:
            continue
        rows = [dict(r) for r in conn.execute(
            "SELECT i.*, a.name account, d.name debt, s.name sub FROM items i LEFT JOIN accounts a ON a.id=i.account_id "
            "LEFT JOIN debts d ON d.id=i.debt_id LEFT JOIN subscriptions s ON s.id=i.subscription_id "
            "WHERE i.month_id=? ORDER BY i.sort, i.id", (ex["id"],))]
        if not (rows or ex["gross"] or ex["living_budget"] or preview["_statuses"].get(str(ex["id"])) == "done"):
            continue
        preview["_existing"][m["month"]] = {
            "rows": rows, "gross": ex["gross"] or 0, "living_budget": ex["living_budget"] or 0,
            "done": preview["_statuses"].get(str(ex["id"])) == "done",
            "balances": {f"debt:{r['debt_id']}": (r["name"], r["balance"]) for r in conn.execute(
                "SELECT b.debt_id, b.balance, d.name FROM debt_balances b JOIN debts d ON d.id=b.debt_id "
                "WHERE b.year=? AND b.month=?", (preview["year"], m["month"]))}}
        diff = _replace_diff(preview, m, defaults, _resolve_items(m, defaults))
        summary = _loss_summary(diff)
        lost = _lost_links(conn, m, ex["id"], _resolve_items(m, defaults), {k: v["target"] for k, v in links.items()})
        if lost:
            flag("replace_links", m["sheet"], "A1", f"Blad {m['sheet']}: om du väljer Ersätt följer dessa uppgifter inte "
                 f"med automatiskt: {'; '.join(lost)}. Totalt gäller: {summary}. Hela listan visas vid månaden. "
                 "Hoppa över och Sammanfoga påverkas inte.",
                 [{"value": STOP, "label": "Välj… (stoppar Ersätt)"},
                  {"value": "accept", "label": "Jag har kontrollerat, ersätt ändå"}], STOP,
                 {"month": m["month"], "links": lost})
        else:
            # Även en oförändrad fil kan tappa poster vid senare val.
            # Frågan visas bara när den aktuella jämförelsen visar en förlust.
            flag("replace_loss", m["sheet"], "A1", f"Blad {m['sheet']}: granska uppgifterna som ändras eller försvinner "
                 "i listan vid månaden innan du bekräftar Ersätt.",
                 [{"value": STOP, "label": "Välj… (stoppar Ersätt)"},
                  {"value": "accept", "label": "Jag har kontrollerat, ersätt ändå"}], STOP, {"month": m["month"]})


def _debt_kind(label):
    l = label.lower()
    if "intern" in l or "lån från" in l or "lånat av" in l:
        return "internal"
    if re.search(r"kredit|kort|faktura", l):
        return "credit"
    return "loan"


def _debit_name(date):
    return date or DEBIT_START.lower()


def _merge_entries(preview, m):
    """Filens poster för en månad, oberoende av användarens val."""
    options = {f["id"]: {o["value"].partition(":")[0] for o in f["options"]} & set(ALL_KINDS) for f in preview["flags"]}
    out = [{"ref": it["ref"], "label": it["label"], "amount": it["amount"],
            "kinds": {it["kind"]} | options.get(it.get("flag"), set()),
            "purpose": "other" if it["kind"] == "reserve_alloc" else None,
            "link": it.get("link") if it["kind"] == "reserve_alloc" else None,
            # H14 och H15 kan vara summan av flera betalningar i appen
            "pays": (it["link"], it["payment_class"]) if it["group"] == "review" and it.get("flag")
            and it["kind"] == "reserve_payment" else None,
            "role": it.get("role"), "merged": it.get("merged"), "group": it["group"],
            "method": it.get("method"), "due": _debit_value(it["kind"], it)[0] if it.get("debit_known") else None,
            "debit_known": it.get("debit_known") and not it.get("debit_flag"),
            "income_kind": it["kind"] if it.get("kind_known") else None} for it in m["items"]]
    for key, x in m["field_links"].items():
        out.append({"ref": x["ref"], "label": ALLOC_LABEL[key], "amount": x["amount"],
                    "kinds": {"reserve_alloc"}, "purpose": key, "link": x["link"]})
    for f in preview["flags"]:
        if f["type"] == "outside_sum" and f["sheet"] == m["sheet"]:
            out.append({"ref": f["ref"], "label": f["data"]["label"], "amount": f["data"]["amount"],
                        "kinds": {"bill", "other_income"}, "purpose": None})
    return out


def _merge_plan(conn, preview, m, month_id, links, pairs=None):
    """Parar ihop filens poster en och en med månadens befintliga poster.

    Returnerar {cell: (status, förklaring)} där status är new, same eller conflict. Importerade poster känns igen
    på både nuvarande namn och namnet vid importen, så en omdöpt post varken dubbleras eller skrivs över.
    pairs fylls med {cell: radnummer i appen} för poster som finns på båda ställena.
    """
    pairs = {} if pairs is None else pairs
    imported = {}
    for b in conn.execute("SELECT id, snapshot FROM import_batches WHERE undone=0 AND year=?", (preview["year"],)):
        for it in json.loads(b["snapshot"] or "{}").get("items", []):
            if it["month_id"] == month_id and it["source_ref"].startswith(m["sheet"] + "!"):
                imported[(b["id"], it["id"], it["source_ref"])] = it
    rows = []
    for r in conn.execute("SELECT i.*, a.purpose FROM items i LEFT JOIN accounts a ON a.id=i.account_id "
                          "WHERE i.month_id=? ORDER BY i.id", (month_id,)):
        r = dict(r)
        orig = imported.pop((r["import_batch"], r["id"], r["source_ref"]), None)
        r["names"] = {(x["kind"], _match(x["label"])) for x in (r, orig) if x}
        rows.append(r)
    removed = {(x["kind"], _match(x["label"])) for x in imported.values()}
    plan, taken = {}, set()

    def _same_reserve(r, link, ptype):
        target = links[link]["target"]
        cls = r["purpose"] if r["purpose"] in ("transport", "tax") else "other"
        account = target == f"account:{r['account_id']}" if target else cls == link[1]
        return account and (link[1] != "tax" or payment_class(r) == ptype)

    def same(e, r):
        taken.add(r["id"])
        pairs[e["ref"]] = [r["id"]]
        text = f"finns redan som '{r['label']}'"
        if r["budget"] != e["amount"]:
            text += f", {money.fmt(r['budget'])} i appen behålls ({money.fmt(e['amount'])} i filen)"
        if e.get("debit_known") and direct_debit(r) and r["due_date"] != e["due"]:
            text += f", dragning {_debit_name(r['due_date'])} i appen behålls ({_debit_name(e['due'])} i filen)"
        if e.get("income_kind") and r["kind"] != e["income_kind"]:
            text += f", typen {KIND_LABEL[r['kind']]} i appen behålls ({KIND_LABEL[e['income_kind']]} i filen)"
        plan[e["ref"]] = ("same", text)

    entries = _merge_entries(preview, m)
    for e in entries:
        e["names"] = {(k, _match(e["label"])) for k in e["kinds"]}
        e["cell"] = f"{m['sheet']}!{e['ref']}"
    # Samma konto går först, så att två reserver av samma typ hålls isär.
    allocated = [r for r in rows if r["kind"] == "reserve_alloc" and r["account_id"]]
    for e in entries:
        if e["purpose"] in ALLOC_LABEL:
            mine = [r for r in allocated if links[e["link"]]["target"] == f"account:{r['account_id']}"]
            if mine:
                taken.update(r["id"] for r in mine)
                same(e, mine[0])
    others = {links[e["link"]]["target"] for e in entries
              if e["purpose"] == "other" and e.get("link") and e["link"][2] is not None}
    for e in entries:
        if e["ref"] in plan or (e["purpose"] == "other" and e.get("link") and e["link"][2] is not None):
            continue
        mine = [r for r in rows if e["purpose"] and r["kind"] == "reserve_alloc" and r["id"] not in taken
                and (e["purpose"] == "other" or f"account:{r['account_id']}" not in others)
                and (r["purpose"] if r["purpose"] in ("transport", "tax") else "other") == e["purpose"]]
        if mine:
            taken.update(r["id"] for r in mine)
            same(e, mine[0])
    # Avsättningar per konto paras en och en. Finns andra avsättningar kvar kan beloppet redan ingå i dem.
    allocs = [r for r in rows if r["kind"] == "reserve_alloc" and r["purpose"] not in ("transport", "tax")]
    for e in entries:
        if e["ref"] in plan or not e.get("link"):
            continue
        target = links[e["link"]]["target"]
        match = [r for r in rows if r["kind"] == "reserve_alloc" and r["id"] not in taken
                 and target == (f"account:{r['account_id']}" if r["account_id"] else "none")]
        if match:
            same(e, min(match, key=lambda r: (_norm(r["label"]) != _norm(e["label"]), r["budget"] != e["amount"])))
        elif allocs:
            plan[e["ref"]] = ("conflict", "månaden har redan avsättningar till reserver. Beloppet kan ingå i dem.")
    for by_cell in (True, False):
        for e in entries:
            if e["ref"] in plan:
                continue
            match = [r for r in rows if r["id"] not in taken and (
                r["source_ref"] == e["cell"] and _match(e["label"]) in {n for _, n in r["names"]} if by_cell
                else r["names"] & e["names"])]
            if match:
                same(e, min(match, key=lambda r: r["budget"] != e["amount"]))
    # Samlingsrader sist. Då återstår bara de poster som kan vara delar av dem.
    for e in entries:
        if e["ref"] in plan or not (e.get("merged") or e.get("role") == "total"):
            continue
        saving = "savings_transfer" in e["kinds"]
        group = (saving, e["method"] or "")
        kinds = GROUP_META[e["group"]][2]
        own = [r for r in rows if r["id"] not in taken and r["kind"] in kinds and (r["kind"] == "savings_transfer") == saving
               and (e["method"] is None or merge_group(r, True) == group)]
        if e.get("merged") == len(own) and sum(eff(r) for r in own) == e["amount"]:
            taken.update(r["id"] for r in own)
            pairs[e["ref"]] = [r["id"] for r in own]
            plan[e["ref"]] = ("same", "samlingsraden motsvarar " + ", ".join(f"'{r['label']}'" for r in own) + " i appen")
        else:
            plan[e["ref"]] = ("conflict", "raden är en summa av flera poster. Delarna kan redan finnas i månaden.")
    for e in entries:
        if e["ref"] in plan:
            continue
        free = [r for r in rows if r["id"] not in taken]
        cell = next((r for r in free if r["source_ref"] == e["cell"]), None)
        # Egna rader saknar cellreferens. Äldre exporter kan sakna inkomsttyp även när beloppet ändrats.
        income = next((r for r in free if r["kind"] in INCOME_KINDS and e["kinds"].intersection(INCOME_KINDS)
                       and _norm(e["label"]) == _norm(r["label"])), None)
        twin = next((r for r in free if e["amount"] and e["amount"] in (r["budget"], r["actual"])
                     and r["kind"] in e["kinds"]), None)
        if cell:
            why = f"cellen innehöll tidigare '{cell['label']}' ({money.fmt(cell['budget'])}). Bytt namn eller ny post?"
        elif any(r["names"] & e["names"] for r in rows):
            why = "filen har fler rader med samma namn än månaden i appen."
        elif income:
            why = f"det finns redan en inkomst med samma namn under {KIND_LABEL[income['kind']]} ({money.fmt(income['budget'])}). Är det en ny post?"
        elif e["kinds"].intersection(("card_sub", "autogiro", "bill")) and any(
                r["subscription_id"] and _norm(e["label"]) == _norm(r["label"]) for r in rows):
            why = "ett schemalagt abonnemang med samma namn är redan bokfört i en annan grupp."
        elif e["names"] & removed:
            why = "posten importerades tidigare men har tagits bort eller ersatts i appen."
        elif e.get("pays") and any(r["kind"] == "reserve_payment" and _same_reserve(r, *e["pays"]) for r in free):
            why = "månaden har redan betalningar av samma typ ur reserven. Beloppet kan ingå i dem."
        elif bundle := next((r for r in free if r["kind"] in e["kinds"] and MERGED_RE.fullmatch(r["label"])), None):
            why = f"månaden har samlingsposten '{bundle['label']}', som kan innehålla beloppet."
        elif twin:
            why = f"beloppet är samma som för '{twin['label']}', som saknas i filen. Bytt namn eller ny post?"
        else:
            plan[e["ref"]] = ("new", "")
            continue
        plan[e["ref"]] = ("conflict", why)
    return plan, {e["ref"]: e for e in entries}


def _preview_merge(conn, preview, flag, links):
    """Redovisar vad Sammanfoga skulle göra med varje befintlig månad och frågar vid osäkerhet."""
    out = []
    for m in preview["months"]:
        ex = conn.execute("SELECT id FROM months WHERE year=? AND month=?", (preview["year"], m["month"])).fetchone()
        if not ex or m["empty"] or not conn.execute("SELECT 1 FROM items WHERE month_id=?", (ex["id"],)).fetchone():
            continue
        plan, entries = _merge_plan(conn, preview, m, ex["id"], links, preview["_pairs"].setdefault(m["month"], {}))
        rows = [{"ref": k, "label": entries[k]["label"], "amount": entries[k]["amount"], "status": st, "reason": why}
                for k, (st, why) in plan.items()]
        out.append({"month": m["month"], "sheet": m["sheet"], "rows": rows})
        for r in rows:
            if r["status"] == "conflict":
                flag("merge_conflict", m["sheet"], r["ref"],
                     f"Blad {m['sheet']} {r['ref']} '{r['label']}' ({money.fmt(r['amount'])}): {r['reason']}",
                     [{"value": STOP, "label": "Välj… (stoppar sammanfogning)"},
                      {"value": "add", "label": "Lägg till som ny post"},
                      {"value": "skip", "label": "Behåll appens version"}], STOP, {"month": m["month"]})
    return out


def _check_open_choices(preview, m, decisions, plan, active, merge, extra=()):
    """Stoppa innan något skrivs om månaden har obesvarade frågor."""
    kept = {cref for cref, (status, _) in plan.items() if status == "same" or (
        status == "conflict" and decisions.get(f"merge_conflict:{m['sheet']}:{cref}") == "skip")}
    todo = [f["text"] for f in _blocking(preview, m, decisions, merge, kept)] + list(extra)
    for cref, (status, why) in plan.items():
        if status == "conflict" and cref in active and decisions.get(
                f"merge_conflict:{m['sheet']}:{cref}") not in ("add", "skip"):
            todo.append(f"Blad {m['sheet']} {cref}: {why}")
    if todo:
        more = f" Ytterligare {len(todo) - 3} val återstår på bladet." if len(todo) > 3 else ""
        raise ImportFailure("Importen stoppades. Välj hantering i förhandsgranskningen eller ange kolumnmappning. "
                            + " ".join(todo[:3]) + more)


def commit(conn, preview, decisions=None, strategies=None):
    """Skriver importen i EN transaktion (anroparen håller tx). Returnerar batch-id och sammanfattning."""
    given = decisions or {}
    # En äldre klient som inte svarar om bruttolön och levnadsbudget behåller appens värden, som tidigare.
    decisions = {**{f["id"]: "keep" if f["type"] == "merge_field" else f["default"] for f in preview["flags"]}, **given}
    strategies = strategies or {}
    if given.get(YEAR_FLAG) == STOP:
        raise ImportFailure("Importen stoppades. " + next(f["text"] for f in preview["flags"] if f["id"] == YEAR_FLAG))
    year = preview["year"]
    cur = conn.execute("INSERT INTO import_batches(file_sha256, filename, year) VALUES(?,?,?)",
                       (preview["sha256"], preview["filename"], year))
    batch = cur.lastrowid
    snapshot = {"months": [], "deleted_items": [], "debt_balances": [], "created_debts": [], "debt_rows": [],
                "new_reserves": [], "account_rows": [], "statuses": {}, "basis": {}}
    summary = {"months_created": 0, "months_merged": 0, "months_replaced": 0, "months_skipped": [],
               "months_empty": [], "items": 0, "debt_balances": 0, "ignored": 0, "skipped_items": []}
    tr = reserve_id(conn, "transport")
    tx_ = reserve_id(conn, "tax")
    series = {}
    for r in conn.execute("SELECT kind, label, account_id, series_key FROM items WHERE series_key IS NOT NULL ORDER BY id"):
        series.setdefault((r["kind"], _norm(r["label"]), r["account_id"]), r["series_key"])
    links = _link_plan(conn, preview)
    for key, old in (preview.get("_links") or {}).items():
        # Ett lån eller konto som visades i förhandsgranskningen får inte tyst bytas mot ett annat.
        if not old["flag"] and not old["target"].startswith("new:") and (
                links[key]["flag"] or links[key]["target"] != old["target"]):
            raise ImportFailure("Lån eller konton har ändrats efter förhandsgranskningen. Läs in filen igen.")
    made = {}

    def linked(key):
        """Id för lån eller konto enligt plan och val. Nya skapas först när de behövs."""
        link = links[key]
        value = _choice(link, decisions)
        if value in (None, "none"):
            return None
        how, _, name = value.partition(":")
        if how != "new":
            return int(name)
        slot = (key[0], link["scope"], _norm(name))
        if slot not in made:
            if key[0] == "loan":
                made[slot] = conn.execute("INSERT INTO debts(name, kind) VALUES(?,?)", (name, _debt_kind(name))).lastrowid
                snapshot["created_debts"].append(made[slot])
                snapshot["debt_rows"].append(dict(conn.execute("SELECT * FROM debts WHERE id=?", (made[slot],)).fetchone()))
            else:
                purpose = link.get("purpose") or link["scope"]
                kind = "reserve"
                if purpose == "bank":
                    kind, purpose = "bank", ""
                elif purpose == "isk":
                    kind = "savings"
                elif purpose == "savings":
                    purpose = ""
                    kind = "child_savings" if link.get("kind") == "child_savings" else "savings"
                made[slot] = aid = conn.execute("INSERT INTO accounts(name, kind, purpose) VALUES(?,?,?)",
                                                (name, kind, purpose)).lastrowid
                forget_account(conn, aid)
                snapshot["new_reserves"].append(aid)
                snapshot["account_rows"].append(dict(conn.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()))
        return made[slot]

    for m in preview["months"]:
        mnum = m["month"]
        if _left_out(preview, m, decisions):
            summary["months_empty" if m["empty"] else "months_skipped"].append(mnum)
            continue
        ex = conn.execute("SELECT * FROM months WHERE year=? AND month=?", (year, mnum)).fetchone()
        n_items = conn.execute("SELECT COUNT(*) FROM items WHERE month_id=?", (ex["id"],)).fetchone()[0] if ex else 0
        strat = strategies.get(str(mnum)) or strategies.get(mnum) or "skip"
        filled = bool(ex and (n_items or ex["gross"] or ex["living_budget"] or ex["note"]
                              or _statuses(conn, year).get(str(ex["id"])) == "done"))
        if filled and strat == "skip":
            summary["months_skipped"].append(mnum)
            continue
        resolved = _resolve_items(m, decisions)
        outside = [f for f in preview["flags"] if f["type"] == "outside_sum" and f["sheet"] == m["sheet"]
                   and decisions.get(f["id"]) in ("bill", "other_income")]
        plan = _merge_plan(conn, preview, m, ex["id"], links)[0] if n_items and strat == "merge" else {}
        active = ({it["ref"] for _, it in resolved} | {f["ref"] for f in outside}
                  | {m["field_refs"][k] for k in ALLOC_LABEL if k in m["given"]})
        replacing = bool(ex and n_items and strat == "replace")
        for _, it in resolved:
            if it.get("account_id"):
                now = conn.execute("SELECT name, purpose FROM accounts WHERE id=? AND kind='reserve' AND archived=0",
                                   (it["account_id"],)).fetchone()
                shown = next(f for f in preview["flags"] if f["id"] == it["flag"])["data"]["reserves"]
                if not now or list(now) != shown.get(str(it["account_id"])):
                    raise ImportFailure("Lån eller konton har ändrats efter förhandsgranskningen. Läs in filen igen.")
        todo = {}

        def adds(cref):
            status = plan.get(cref, ("new",))[0]
            return status == "new" or (status == "conflict"
                                       and decisions.get(f"merge_conflict:{m['sheet']}:{cref}") == "add")
        for x in [*m["debts"], *(it for kind, it in resolved if kind == it["kind"] and adds(it["ref"])),
                  *(x for x in m["field_links"].values() if adds(x["ref"]))]:
            if x.get("link") and _choice(links[x["link"]], decisions) is None:
                todo[links[x["link"]]["flag"]["id"]] = links[x["link"]]["flag"]["text"]
        if replacing and decisions.get(f"replace_links:{m['sheet']}:A1") == STOP and _lost_links(
                conn, m, ex["id"], resolved, {k: _choice(v, decisions) for k, v in links.items()}):
            todo["replace"] = next(f["text"] for f in preview["flags"] if f["id"] == f"replace_links:{m['sheet']}:A1")
        loss = next((f for f in preview["flags"] if f["id"] == f"replace_loss:{m['sheet']}:A1"), None)
        if ex and strat == "replace" and loss and given.get(loss["id"]) == STOP:
            diff = _replace_diff(preview, m, decisions, resolved)
            if diff and diff["losses"]:
                todo["replace"] = f"{loss['text']} {_loss_summary(diff)}."
        _check_open_choices(preview, m, decisions, plan, active, filled and strat == "merge", todo.values())
        chosen = {}
        for d in m["debts"]:
            value = _choice(links[d["link"]], decisions)
            if value != "none" and chosen.setdefault(value, d["ref"]) != d["ref"]:
                raise ImportFailure(f"Blad {m['sheet']}: saldona i {chosen[value]} och {d['ref']} är kopplade till samma lån. "
                                    "Välj olika lån eller hoppa över ett saldo.")

        def skipped(cref, label, amount, reason):
            summary["skipped_items"].append({"month": mnum, "ref": cref, "label": label, "amount": amount,
                                             "reason": reason})

        def wanted(sref, label, amount):
            """Avgör om filens rad ska läggas till. Varje överhoppad rad redovisas."""
            status, why = plan.get(sref, ("new", ""))
            if adds(sref):
                return True
            summary["ignored"] += 1
            skipped(sref, label, amount, why if status == "same" else "appens version behölls enligt ditt val")
            return False

        if ex:
            status = _statuses(conn, year).get(str(ex["id"]))
            if "_statuses" in preview and preview["_statuses"].get(str(ex["id"])) != status:
                raise ImportFailure(f"Status för blad {m['sheet']} ändrades efter förhandsgranskningen. Läs in filen igen.")
            snapshot["statuses"][str(ex["id"])] = status
            snapshot["basis"][str(ex["id"])] = _month_basis(conn, ex["id"])
            snapshot["months"].append({"id": ex["id"], "gross": ex["gross"], "living_budget": ex["living_budget"],
                                       "note": ex["note"]})
            mid = ex["id"]
            if replacing:
                for it in conn.execute("SELECT * FROM items WHERE month_id=?", (mid,)):
                    snapshot["deleted_items"].append(dict(it))
                conn.execute("DELETE FROM items WHERE month_id=?", (mid,))
                summary["months_replaced"] += 1
            elif n_items:
                summary["months_merged"] += 1
            else:
                summary["months_created"] += 1
            if filled and strat == "merge":
                for key, col in MONTH_FIELDS:
                    if key not in m["given"] or m["fields"][key] == (ex[col] or 0):
                        continue
                    if decisions.get(f"merge_field:{m['sheet']}:{m['field_refs'][key]}") == "file":
                        conn.execute(f"UPDATE months SET {col}=? WHERE id=?", (m["fields"][key], mid))
                    else:
                        skipped(m["field_refs"][key], FIELD_NAME[key].capitalize(), m["fields"][key],
                                f"{money.fmt(ex[col] or 0)} i appen behålls")
            else:
                conn.execute("UPDATE months SET gross=?, living_budget=? WHERE id=?",
                             (*(_month_value(preview, m, key, decisions, ex[col] or 0) for key, col in MONTH_FIELDS), mid))
        else:
            cur = conn.execute("INSERT INTO months(year, month, gross, living_budget, import_batch) VALUES(?,?,?,?,?)",
                               (year, mnum, m["fields"]["gross"], m["fields"]["living"], batch))
            mid = cur.lastrowid
            summary["months_created"] += 1
        def insert(kind, label, amount, sref, marker="", note="", pay_day=None, account=None, recurring=1,
                   category="", details=None):
            if kind in ("reserve_alloc", "reserve_payment") and not account:
                raise ImportFailure(f"Blad {m['sheet']} {sref} saknar reservkonto. Skapa eller välj en reserv före import.")
            key = (kind, _norm(label))
            method = _method_value(kind, details or {})
            due, anchor = _debit_value(kind, details or {})
            # Lika namngivna poster på olika konton är skilda serier vid kopiering till nästa månad.
            sk = series.get((*key, account)) or (series.get((*key, None)) if account in (None, tr, tx_) else None)
            if not sk:
                sk = new_series()
            series[(*key, account)] = sk
            conn.execute("INSERT INTO items(month_id, kind, label, category, budget, marker, note, pay_day, "
                         "account_id, recurring, source_ref, series_key, import_batch, method, payment_class, due_date, "
                         "anchor_day, payment_group) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (mid, kind, label, category, amount, marker, note, pay_day, account, recurring,
                          f"{m['sheet']}!{sref}", sk, batch, method, (details or {}).get("payment_class"), due, anchor,
                          (details or {}).get("payment_group")))
            if kind=="debt_payment" and details:
                iid=conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                did = linked(details["link"]) if details.get("link") else None
                conn.execute("UPDATE items SET debt_id=?,amort=?,interest=? WHERE id=?",
                             (did, details.get("amort"),details.get("interest"),iid))
            summary["items"] += 1

        for kind, it in resolved:
            if not wanted(it["ref"], it["label"], it["amount"]):
                continue
            acc = it.get("account_id")
            if it.get("account_ref") and kind == it["kind"]:
                acc = linked(it["link"])
            insert(kind, it["label"], it["amount"], it["ref"], it["marker"], it["info"], _day_value(it, decisions), acc,
                   _recurring_value(kind, it, decisions), CATEGORY.get(it["group"], ""), it)
        # En skriven nolla för transport bevaras som budgetrad. En tom cell ger ingen rad.
        for key, x in m["field_links"].items():
            if wanted(x["ref"], ALLOC_LABEL[key], x["amount"]):
                insert("reserve_alloc", ALLOC_LABEL[key], x["amount"], x["ref"], account=linked(x["link"]),
                       recurring=_recurring_value("reserve_alloc", x, decisions))
        for f in outside:
            if wanted(f["ref"], f["data"]["label"], f["data"]["amount"]):
                insert(decisions[f["id"]], f["data"]["label"], f["data"]["amount"], f["ref"], recurring=0)
        for d in m["debts"]:
            did = linked(d["link"])
            if not did:
                summary["ignored"] += 1
                skipped(d["ref"], d["label"], d["balance"], "skuldsaldot hoppades över enligt ditt val")
                continue
            prev = conn.execute("SELECT * FROM debt_balances WHERE debt_id=? AND year=? AND month=?",
                                (did, year, mnum)).fetchone()
            if prev and strat == "merge":
                if prev["balance"] != d["balance"]:
                    skipped(d["ref"], d["label"], d["balance"], f"skuldsaldot {money.fmt(prev['balance'])} i appen behålls")
                continue
            if prev:
                snapshot["debt_balances"].append(dict(prev))
                conn.execute("DELETE FROM debt_balances WHERE id=?", (prev["id"],))
            conn.execute("INSERT INTO debt_balances(debt_id, year, month, balance, source_ref, import_batch) "
                         "VALUES(?,?,?,?,?,?)", (did, year, mnum, d["balance"], f"{m['sheet']}!{d['ref']}", batch))
            summary["debt_balances"] += 1

    keep_notes = [f for f in preview["flags"] if f["type"] == "year_single_month" and decisions.get(f["id"]) == "note"]
    for name, sh in preview["_sheets"].items():
        if name in MONTH_SHEETS:
            continue
        cells = []
        for (c, r), cell in sorted(sh["cells"].items(), key=lambda x: (x[0][1], x[0][0])):
            v = cell["v"]
            cells.append({"ref": ref(c, r), "c": c, "r": r, "v": v if isinstance(v, (int, float, str)) or v is None else str(v),
                          "f": cell["f"], **_ore(v)})
        meta = {"cells": cells, "total": len(cells), "notes": [f["text"] for f in keep_notes if f["sheet"] == name]}
        conn.execute("INSERT INTO supplementary_sheets(import_batch, name, cells) VALUES(?,?,?)",
                     (batch, name, json.dumps(meta, ensure_ascii=False)))
    summary["transport_zero_preserved"] = True
    summary["unmapped"] = len(preview["unmapped"])
    summary["flags"] = len(preview["flags"])
    if preview.get("file_year") not in (None, year):
        summary["file_year"] = preview["file_year"]
    snapshot["after"] = import_state(conn, year)
    snapshot["status_after"] = _statuses(conn, year)
    if snapshot["deleted_items"]:
        snapshot["replace_state"] = item_state(conn, year)
        snapshot["replace_links"] = history.links(conn, [{"rows": snapshot["deleted_items"], "checks": []}])
    snapshot["items"] = [dict(r) for r in conn.execute("SELECT * FROM items WHERE import_batch=?", (batch,))]
    conn.execute("UPDATE import_batches SET snapshot=?, summary=? WHERE id=?",
                 (json.dumps(snapshot), json.dumps(summary), batch))
    counts = {**summary, "skipped_items": len(summary["skipped_items"])}
    audit(conn, "import", f"batch {batch} {preview['filename']} {counts}")
    return batch, summary


def _ore(value):
    """Beloppet i ören för manuell mappning, avrundat med samma regel som i resten av appen."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return {"ore": money.to_ore(value)}
        except money.AmountError:
            pass
    return {}


def _statuses(conn, year):
    """Användarens status per månad. Nycklarna är text för att överleva sparning som JSON."""
    return {str(r["id"]): r["value"] for r in conn.execute(
        "SELECT mo.id, s.value FROM months mo JOIN meta s ON s.key='month-status-'||mo.id WHERE mo.year=?", (year,))}


def _item_values(row):
    # Bevara kontrollsumman för importer från före tillägget av fliknamn.
    return [row[k] for k in row.keys() if k != "payment_group" or row[k] is not None]


def _month_basis(conn, mid):
    from .planning import digest
    return digest([[_item_values(r) for r in conn.execute(sql, (mid,))] for sql in (
        "SELECT gross, living_budget, note FROM months WHERE id=?", "SELECT * FROM items WHERE month_id=? ORDER BY id")])


def item_state(conn, year):
    from .planning import digest
    return digest([_item_values(r) for r in conn.execute(
        "SELECT i.* FROM items i JOIN months mo ON mo.id=i.month_id WHERE mo.year=? ORDER BY i.id", (year,))])


def import_state(conn, year):
    """Stoppa ångra om andra ändringar annars kan skrivas över."""
    from .planning import digest
    return digest([[list(r) for r in conn.execute(sql, (year,))] for sql in (
        "SELECT * FROM months WHERE year=? ORDER BY id",
        "SELECT * FROM debt_balances WHERE year=? ORDER BY id",
        "SELECT * FROM debts WHERE id IN (SELECT debt_id FROM debt_balances WHERE year=?) ORDER BY id")])


def _remove_account(conn, aid):
    if conn.execute("DELETE FROM accounts WHERE id=? AND NOT EXISTS(SELECT 1 FROM items WHERE account_id=accounts.id)",
                    (aid,)).rowcount:
        forget_account(conn, aid)


def _remove_debts(conn, snap, verified):
    """Tar bort orörda lån som importen skapade. Returnerar de lån som behålls, med skäl."""
    kept = []
    rows = {r["id"]: r for r in snap.get("debt_rows", [])}
    for did in snap.get("created_debts", []):
        now = conn.execute("SELECT * FROM debts WHERE id=?", (did,)).fetchone()
        if not now:
            continue
        if did in rows and dict(now) != rows[did]:
            reason = "Lånet har ändrats efter importen."
        elif conn.execute("SELECT 1 FROM debt_balances WHERE debt_id=? UNION SELECT 1 FROM items WHERE debt_id=?",
                          (did, did)).fetchone():
            reason = "Lånet används av andra poster eller saldon."
        elif did not in rows and did not in verified:
            reason = "Importen gjordes i en äldre version. Det går inte att se om lånet har ändrats efteråt."
        else:
            conn.execute("DELETE FROM debts WHERE id=?", (did,))
            continue
        kept.append({"id": did, "name": now["name"], "reason": reason})
    return kept


class UndoConflict(ImportFailure):
    """En återställd post kan inte längre kopplas till samma underlag."""


def undo(conn, batch):
    b = conn.execute("SELECT * FROM import_batches WHERE id=?", (batch,)).fetchone()
    if not b:
        raise ImportFailure("Importen finns inte.")
    if b["undone"]:
        raise ImportFailure("Importen är redan ångrad.")
    snap = json.loads(b["snapshot"] or "{}")
    if snap.get("after") != import_state(conn, b["year"]):
        raise ImportFailure("Året har ändrats efter importen. Ångra stoppades för att skydda senare ändringar.")
    if snap.get("deleted_items") and snap.get("replace_state") != item_state(conn, b["year"]):
        raise ImportFailure("Poster har ändrats efter ersättningen. Ångra stoppades för att undvika dubbletter.")
    if conn.execute("SELECT 1 FROM reserve_checks c JOIN months m ON c.year=m.year AND c.month=m.month "
                    "WHERE m.import_batch=?", (batch,)).fetchone():
        raise ImportFailure("Importen innehåller avstämda månader. Ångra stoppades för att bevara saldona.")
    if conn.execute("SELECT 1 FROM account_transfers t JOIN months m USING(year,month) "
                    "WHERE m.import_batch=?", (batch,)).fetchone():
        raise ImportFailure("Ångra stoppades för att bevara överföringar mellan egna konton.")
    deleted = snap.get("deleted_items", [])
    if deleted:
        actual = history.links(conn, [{"rows": deleted, "checks": []}])
        if actual != snap.get("replace_links", history.links(conn, [])):
            raise UndoConflict("En koppling från före importen kan inte verifieras. Inget har ångrats.")
    status = _statuses(conn, b["year"])
    # Kontrollsumman ovan omfattar hela raden för lån med avläst saldo under året. De är bevisat oförändrade.
    verified = {r[0] for r in conn.execute("SELECT debt_id FROM debt_balances WHERE year=?", (b["year"],))}
    for old in snap["items"]:
        row = conn.execute("SELECT * FROM items WHERE id=? AND import_batch=?", (old["id"], batch)).fetchone()
        if row and all(row[k]==old.get(k) for k in row.keys()):
            conn.execute("DELETE FROM items WHERE id=?", (old["id"],))
    # Kvar är importerade poster som har ändrats och egna poster i månader som importen skapade.
    report = {"kept": [{"month": r["month"], "label": r["label"] or KIND_LABEL.get(r["kind"], ""), "amount": eff(dict(r)),
                        "own": r["import_batch"] != batch} for r in conn.execute(
        "SELECT i.*, mo.month FROM items i JOIN months mo ON mo.id=i.month_id "
        "WHERE i.import_batch=? OR mo.import_batch=? ORDER BY mo.month, i.id", (batch, batch))], "cleared": [], "status": []}
    conn.execute("UPDATE items SET import_batch=NULL WHERE import_batch=?", (batch,))
    rows = {r["id"]: r for r in snap.get("account_rows", [])}
    # Tidiga importer sparade bara numret. En senare ändring kan då inte uteslutas.
    for aid in snap.get("new_reserves", []):
        if aid not in rows:
            continue
        now = conn.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
        if conn.execute("SELECT 1 FROM account_transfers WHERE source=? OR target=?", (aid, aid)).fetchone():
            continue
        if conn.execute("SELECT 1 FROM investment_values WHERE account_id=?", (aid,)).fetchone():
            continue
        if not now or dict(now) != rows[aid] or conn.execute(
                "SELECT 1 FROM reserve_checks WHERE account_id=?", (aid,)).fetchone():
            continue  # kontot har fått egna uppgifter efter importen
        if conn.execute("SELECT 1 FROM meta WHERE (key=? AND value<>'extra') OR (key LIKE 'payroll-from-%' AND value=?)",
                        (f"secondary-bank-{aid}", str(aid))).fetchone():
            continue  # kontot har valts som lönekonto efter importen
        _remove_account(conn, aid)
    conn.execute("DELETE FROM debt_balances WHERE import_batch=?", (batch,))
    for it in snap.get("deleted_items", []):
        cols = list(it.keys())
        if conn.execute("SELECT id FROM items WHERE id=?", (it["id"],)).fetchone():
            raise ImportFailure("En senare post använder samma radnummer. Ångra stoppades.")
        conn.execute(f"INSERT INTO items({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})",
                     [it[c] for c in cols])
    for db_ in snap.get("debt_balances", []):
        if db_.get("import_batch") == batch:
            continue  # äldre importer kunde spara ett saldo från samma import som ursprungligt
        cols = list(db_.keys())
        conn.execute(f"INSERT OR REPLACE INTO debt_balances({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})",
                     [db_[c] for c in cols])
    for m in snap.get("months", []):
        conn.execute("UPDATE months SET gross=?, living_budget=?, note=? WHERE id=?",
                     (m["gross"], m["living_budget"], m["note"], m["id"]))
    conn.execute("DELETE FROM months WHERE import_batch=? AND id NOT IN (SELECT month_id FROM items)", (batch,))
    # Året är oförändrat sedan importen, så fälten i en kvarvarande månad kommer från filen och inte från användaren.
    for m in conn.execute("SELECT * FROM months WHERE import_batch=? AND (gross<>0 OR living_budget<>0) ORDER BY month", (batch,)):
        report["cleared"].append({"month": m["month"], "gross": m["gross"] or 0, "living": m["living_budget"] or 0})
    conn.execute("UPDATE months SET gross=0, living_budget=0 WHERE import_batch=?", (batch,))
    conn.execute("UPDATE months SET import_batch=NULL WHERE import_batch=?", (batch,))
    report["debts"] = _remove_debts(conn, snap, verified)
    conn.execute("DELETE FROM supplementary_sheets WHERE import_batch=?", (batch,))
    _restore_statuses(conn, b["year"], snap, status, report)
    summary = {**json.loads(b["summary"] or "{}"), "undo": report}
    conn.execute("UPDATE import_batches SET undone=1, summary=? WHERE id=?", (json.dumps(summary), batch))
    audit(conn, "import_undo", f"batch {batch}")
    return report


def _restore_statuses(conn, year, snap, before, report):
    """Körs sist, eftersom utlösarna tar bort status när rader ändras. Äldre importer saknar uppgiften."""
    after = snap.get("status_after")
    if after is None:
        return
    for r in conn.execute("SELECT id, month FROM months WHERE year=? ORDER BY month", (year,)).fetchall():
        mid = str(r["id"])
        if before.get(mid) != after.get(mid):
            value = before.get(mid)  # användaren valde status efter importen
            if value:
                report["status"].append({"month": r["month"], "status": value})
        elif mid in snap["statuses"] and _month_basis(conn, r["id"]) == snap["basis"][mid]:
            value = snap["statuses"][mid]
        else:
            continue
        history.put(conn, f"month-status-{mid}", value)
