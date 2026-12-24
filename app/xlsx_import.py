"""Lokal Excel-import med förhandsgranskning, cellreferenser, flaggor, dubblettskydd, transaktion och ångra.

Filen läses enbart i minnet. Makron körs aldrig, externa länkar följs aldrig och formler utvärderas
bara med den egna säkra utvärderaren (app.formula).
"""
import hashlib
import io
import json
import re
import zipfile

import openpyxl

from . import money
from .calc import summarize
from .db import new_series, reserve_id, audit
from .formula import Evaluator, FormulaError, col_to_num, num_to_col, references

MAX_FILE = 15 * 1024 * 1024
MAX_UNZIPPED = 150 * 1024 * 1024
MAX_SUPP_CELLS = 5000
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
SAVINGS_RE = re.compile(r"spar|fond|isk|buffert|pension|barn|aktie|kapital", re.I)
TAX_RE = re.compile(r"skatt", re.I)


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
    sheets = {}
    for ws in wb_f.worksheets:
        wv = wb_v[ws.title]
        cells = {}
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if v is None:
                    continue
                if hasattr(v, "text"):  # ArrayFormula o.d.
                    v = "=" + str(v.text).lstrip("=")
                cached = wv.cell(row=c.row, column=c.column).value
                if isinstance(v, str) and v.startswith("="):
                    cells[(c.column, c.row)] = {"f": v, "v": cached}
                else:
                    if hasattr(v, "isoformat"):
                        v = v.isoformat()[:10]
                    cells[(c.column, c.row)] = {"f": None, "v": v}
        sheets[ws.title.strip()] = {"title": ws.title, "cells": cells}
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
    if isinstance(v, (int, float)):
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


def pay_day_of(info):
    m = re.search(r"\b([12]?\d|3[01])\b", info or "")
    return int(m.group(1)) if m else None


# ---------- analys ----------

def analyze(data, year, mapping=None, filename="", conn=None):
    warnings = check_container(data)
    mapping = validate_mapping(mapping)
    sheets = load_workbook(data)
    book = Book(sheets)
    sha = hashlib.sha256(data).hexdigest()
    flags, unmapped, months = [], [], []

    def flag(ftype, sheet, cref, text, options=None, default=None, data=None):
        fid = f"{ftype}:{sheet}:{cref}"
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
        # flyttade rader: sök ankaretiketter i etikettkolumnen
        for key, pat in ANCHORS.items():
            spec = mp[key]
            lab = text_of(book.cell(sname, spec["label"], spec["row"]))
            if re.search(pat, lab, re.I):
                continue
            hits = [r for r in range(1, 41)
                    if re.search(pat, text_of(book.cell(sname, spec["label"], r)), re.I)
                    and r != spec["row"] and not (4 <= r <= 15 and key != "gross")]
            if key == "tax":
                hits = [r for r in hits if r > 15]
            if key == "transport" and lab == "" and not hits:
                continue
            if len(hits) == 1:
                flag("moved_row", sname, f"{spec['label']}{hits[0]}",
                     f"Blad {sname}: etiketten för {key} hittades på rad {hits[0]} i stället för rad {spec['row']}. "
                     "Den flyttade raden används.", [], None, {"field": key, "from": spec["row"], "to": hits[0]})
                spec["row"] = hits[0]

        def take(col, row):
            c = col_to_num(col)
            used.add((c, row))
            return book.cell(sname, c, row)

        def single(key):
            spec = mp[key]
            take(spec["label"], spec["row"])
            ci = take(spec["value"], spec["row"])
            amt, err = amount_of(ci)
            if err:
                flag("text_amount", sname, ci["ref"], f"Blad {sname} {ci['ref']}: {err}. Värdet räknas som 0.")
            return amt or 0, ci

        fields = {}
        refs = {}
        for key in ("gross", "living", "transport", "tax"):
            fields[key], ci = single(key)
            refs[key] = ci["ref"]

        items = []

        extended = text_of(book.cell(sname,"R",1)) == "Typ för fast utgift"
        if extended:
            for col in "QRSTU":
                take(col,1)
            if text_of(book.cell(sname,"B",25)) == "Övriga reserver":
                take("B",25)
                other_value, err = amount_of(take("C",25))
                if err:
                    flag("text_amount",sname,"C25",err)
                if other_value:
                    items.append(dict(kind="reserve_alloc", label="Övriga reserver", ref="C25",
                                      amount=other_value, group="other", marker="", info="", empty=False))

        def add_rows(group, kind_fn):
            spec = mp[group]
            for r in _rows(spec):
                lab_ci = take(spec["label"], r)
                val_ci = take(spec["value"], r)
                info_ci = take(spec["info"], r) if spec.get("info") else None
                mark_ci = take(spec["marker"], r) if spec.get("marker") else None
                label = text_of(lab_ci)
                amt, err = amount_of(val_ci)
                if err:
                    flag("text_amount", sname, val_ci["ref"], f"Blad {sname} {val_ci['ref']}: {err}. Raden hoppas över.")
                    continue
                if not label and amt is None:
                    continue
                if group == "review" and not amt:
                    continue  # tom/noll granskningsrad = ingen betalning denna månad
                it = {"ref": val_ci["ref"], "label": label or f"Utan etikett ({val_ci['ref']})", "amount": amt or 0,
                      "group": group, "marker": text_of(mark_ci) if mark_ci else "",
                      "info": text_of(info_ci) if info_ci else "", "empty": amt is None}
                if extended and group=="autogiro" and text_of(take("Q",r))=="Sparande":
                    it["kind"]="savings_transfer"
                elif extended and group=="fixed" and text_of(take("R",r))=="Lånebetalning":
                    amort, _ = amount_of(take("S",r))
                    interest, _ = amount_of(take("T",r))
                    if (amort or 0)+(interest or 0) != amt:
                        flag("loan_split",sname,it["ref"],"Betalningen avviker från amortering och ränta. Fördelningen utelämnas.")
                        amort = interest = None
                    it.update(kind="debt_payment", debt=text_of(take("U",r)), amort=amort, interest=interest)
                else:
                    it["kind"] = kind_fn(it)
                if amt is None:
                    it["flag"] = flag("empty_value", sname, val_ci["ref"],
                                      f"Blad {sname} {val_ci['ref']}: '{label}' saknar belopp.",
                                      [{"value": "zero", "label": "Importera med 0 kr"},
                                       {"value": "ignore", "label": "Hoppa över"}], "zero")
                if not label:
                    flag("no_label", sname, val_ci["ref"], f"Blad {sname} {val_ci['ref']}: belopp utan etikett.")
                items.append(it)

        add_rows("income", lambda it: guess_income_kind(it["label"]))
        add_rows("fixed", lambda it: "bill")
        add_rows("subs", lambda it: "card_sub")

        def autogiro_kind(it):
            if SAVINGS_RE.search(it["label"]):
                it["flag"] = flag("autogiro_savings", sname, it["ref"],
                                  f"Blad {sname} {it['ref']}: '{it['label']}' ser ut som sparande i autogiro.",
                                  [{"value": "savings_transfer", "label": "Sparöverföring"},
                                   {"value": "autogiro", "label": "Förbrukning (autogiro)"}], "savings_transfer")
                return "savings_transfer"
            return "autogiro"
        add_rows("autogiro", autogiro_kind)

        def review_kind(it):
            opts = [{"value": "reserve_payment", "label": "Betalning från Fordonsskatt & linser"},
                    {"value": "bill", "label": "Vanlig räkning"},
                    {"value": "card_invoice", "label": "Kreditkortsfaktura (redan bokförda köp)"},
                    {"value": "ignore", "label": "Importera inte"}]
            lab = it["label"].lower()
            row = int(re.sub(r"\D", "", it["ref"]))
            if row == mp["review"]["rows"][0][0] and TAX_RE.search(lab):
                default, text = "reserve_payment", "Etiketten bekräftar skattebetalning. Förval: betalning ur reserv (belastar inte disponibelt igen)."
            elif row == 15 and re.search(r"\b(?:kontakt)?lins(?:er|erna|abonnemang)?\b",lab,re.I):
                default, text = "reserve_payment", "Linser betalas från sparkontot för fordonsskatt och linser."
            elif "ur reserv" in lab:
                default, text = "reserve_payment", "Etiketten anger betalning ur reserv."
            elif "kreditkort" in lab:
                default, text = "card_invoice", "Etiketten anger kreditkortsfaktura."
            else:
                default, text = "bill", "Granska raden: ska den räknas som räkning?"
            if it["amount"] == 0 and default == "bill":
                return "bill"
            it["flag"] = flag("review", sname, it["ref"], f"Blad {sname} {it['ref']} '{it['label']}' "
                              f"({money.fmt(it['amount'])}): {text}", opts, default)
            return default
        add_rows("review", review_kind)
        if extended and text_of(book.cell(sname,"W",1))=="Övrig betalning":
            for col in "WXYZ":
                take(col,1)
            for row in sorted(r for c,r in sheets[sname]["cells"] if c==24 and r>=2):
                label=text_of(take("W",row))
                amount,err=amount_of(take("X",row))
                typ=text_of(take("Y",row))
                name=text_of(take("Z",row))
                if err or amount is None or typ not in ("Kreditkortsfaktura","Transport","Övrig reserv"):
                    flag("text_amount",sname,f"X{row}","Kontrollera extra betalning. Belopp eller typ saknas. Raden hoppas över.")
                    continue
                kind="card_invoice" if typ=="Kreditkortsfaktura" else "reserve_payment"
                items.append(dict(label=label or typ,amount=amount,group="review",ref=f"X{row}",
                                  marker="",info="",empty=False,kind=kind,reserve_name=name,
                                  purpose="transport" if typ=="Transport" else "other"))

        debts = []
        spec = mp["debts"]
        for r in _rows(spec):
            lab = text_of(take(spec["label"], r))
            ci = take(spec["value"], r)
            amt, err = amount_of(ci)
            if err:
                flag("text_amount", sname, ci["ref"], f"Blad {sname} {ci['ref']}: {err}.")
                continue
            if lab and amt is not None:
                debts.append({"ref": ci["ref"], "label": lab, "balance": amt})
            elif lab or amt:
                flag("debt_incomplete", sname, ci["ref"], f"Blad {sname} {ci['ref']}: skuldrad saknar namn eller saldo.")

        # kontrollvärden
        controls = []
        for cref, (label, metric) in CONTROLS.items():
            m = re.match(r"([A-Z]+)(\d+)", cref)
            ci = take(m.group(1), int(m.group(2)))
            take(num_to_col(col_to_num(m.group(1)) - 1), int(m.group(2)))  # etikett till vänster
            amt, err = amount_of(ci)
            controls.append({"ref": cref, "label": label, "metric": metric, "legacy": amt,
                             "formula": ci["formula"], "computed": ci["computed"], "error": ci["error"] or err})

        # alla celler: formler utan cache, belopp utanför summor, omappade
        skip_cols = {col_to_num(mp["income"]["info"]), col_to_num(mp["fixed"]["marker"]), col_to_num(mp["subs"]["marker"])}
        for (c, r), cell in sorted(sheets[sname]["cells"].items(), key=lambda x: (x[0][1], x[0][0])):
            ci = book.cell(sname, c, r)
            if cell["f"] and cell["v"] is None:
                flag("formula_no_cache", sname, ci["ref"],
                     f"Blad {sname} {ci['ref']}: formeln {cell['f']} saknar sparat resultat. "
                     + (f"Beräknat säkert: {ci['value']}" if ci["error"] is None else f"Kunde inte beräknas: {ci['error']}"))
            if (c, r) in used:
                continue
            if c in skip_cols and (c, r) not in used:
                if isinstance(ci["value"], (int, float)) and c != col_to_num(mp["income"]["info"]):
                    pass
                else:
                    unmapped.append({"sheet": sname, "ref": ci["ref"], "value": str(ci["raw"])[:60], "kind": "symbol"})
                    continue
            val = ci["value"]
            is_num = isinstance(val, (int, float)) and not isinstance(val, bool)
            unmapped.append({"sheet": sname, "ref": ci["ref"], "value": str(ci["raw"])[:60],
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

        months.append({"sheet": sname, "month": mnum, "fields": fields, "field_refs": refs, "items": items,
                       "debts": debts, "controls": controls})

    # ÅRS Ekonomi: formler som bara refererar en månad
    if YEAR_SHEET in sheets:
        ys = sheets[YEAR_SHEET]["cells"]
        for (c, r), cell in sorted(ys.items(), key=lambda x: (x[0][1], x[0][0])):
            if not cell["f"]:
                continue
            msheets = {x[0] for x in references(cell["f"], YEAR_SHEET) if x[0] in MONTH_SHEETS}
            if len(msheets) != 1:
                continue
            row_label = " ".join(str(v["v"]) for (cc, rr), v in ys.items()
                                 if rr == r and cc < c and isinstance(v["v"], str))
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

    supplementary = []
    for s in other:
        cells = sheets[s]["cells"]
        supplementary.append({"name": s, "cells": len(cells)})

    preview = {"filename": filename, "sha256": sha, "year": year, "warnings": warnings, "months": months,
               "flags": flags, "unmapped": unmapped, "supplementary": supplementary, "mapping": mapping,
               "duplicate_file": False, "existing_months": []}
    if conn is not None:
        dup = conn.execute("SELECT id, created FROM import_batches WHERE file_sha256=? AND undone=0",
                           (sha,)).fetchone()
        preview["duplicate_file"] = bool(dup)
        if dup:
            preview["duplicate_of"] = {"id": dup["id"], "created": dup["created"]}
        ex = {r["month"]: r["n"] for r in conn.execute(
            "SELECT mo.month, COUNT(i.id) n FROM months mo LEFT JOIN items i ON i.month_id=mo.id "
            "WHERE mo.year=? GROUP BY mo.id", (year,))}
        preview["existing_months"] = [{"month": k, "items": v} for k, v in sorted(ex.items())]
    preview["_sheets"] = sheets
    _attach_comparison(preview, {f["id"]: f["default"] for f in flags})
    preview["counts"] = {
        "months": len(months), "items": sum(len(m["items"]) for m in months),
        "flags": len(flags), "unmapped": len(unmapped), "supplementary": len(supplementary),
    }
    return preview


def _resolve_items(month, decisions):
    """Tillämpar användarens val. Returnerar lista med (kind, item)."""
    out = []
    for it in month["items"]:
        kind = it["kind"]
        fid = it.get("flag")
        if fid:
            choice = decisions.get(fid)
            if it.get("empty"):
                if choice == "ignore":
                    continue
            elif choice:
                if choice == "ignore":
                    continue
                kind = choice
        out.append((kind, it))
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
        s = summarize({"gross": m["fields"]["gross"], "living_budget": m["fields"]["living"]}, items + extra,
                      accounts)
        comp = []
        for c in m["controls"]:
            if c["metric"] in ("fixed", "subs", "autogiro"):
                prop = s["bills"][c["metric"]]
            elif c["metric"]:
                prop = s[c["metric"]]
            else:
                prop = None
            diff = None if (prop is None or c["legacy"] is None) else prop - c["legacy"]
            note = ""
            if diff:
                if c["metric"] in ("bills_total", "fixed", "left", "disposable", "extra") and any(
                        k in ("reserve_payment", "card_invoice") for k, _ in _resolve_items(m, decisions)):
                    note = "Äldre kalkyl räknar betalning ur reserv/kreditkortsfaktura som räkning – dubbelbelastning."
                else:
                    note = "Avvikelse mellan sparad summa och beräknade poster."
            comp.append({**c, "proposal": prop, "diff": diff, "note": note})
        m["comparison"] = comp
        m["proposal"] = {k: s[k] for k in ("income_total", "bills_total", "left", "disposable", "extra")}


def public_preview(p):
    return {k: v for k, v in p.items() if not k.startswith("_")}


# ---------- genomförande ----------

def _norm(label):
    return re.sub(r"\s+", " ", (label or "").strip().lower())


def _debt_kind(label):
    l = label.lower()
    if "intern" in l or "lån från" in l or "lånat av" in l:
        return "internal"
    if re.search(r"kredit|kort|faktura", l):
        return "credit"
    return "loan"


def commit(conn, preview, decisions=None, strategies=None):
    """Skriver importen i EN transaktion (anroparen håller tx). Returnerar batch-id och sammanfattning."""
    decisions = {**{f["id"]: f["default"] for f in preview["flags"]}, **(decisions or {})}
    strategies = strategies or {}
    year = preview["year"]
    cur = conn.execute("INSERT INTO import_batches(file_sha256, filename, year) VALUES(?,?,?)",
                       (preview["sha256"], preview["filename"], year))
    batch = cur.lastrowid
    snapshot = {"months": [], "deleted_items": [], "debt_balances": [], "created_debts": []}
    summary = {"months_created": 0, "months_merged": 0, "months_replaced": 0, "months_skipped": [],
               "items": 0, "debt_balances": 0, "ignored": 0}
    tr = reserve_id(conn, "transport")
    tx_ = reserve_id(conn, "tax")
    series = {}
    for r in conn.execute("SELECT kind, label, series_key FROM items WHERE series_key IS NOT NULL ORDER BY id"):
        series.setdefault((r["kind"], _norm(r["label"])), r["series_key"])
    debts = {_norm(r["name"]): r["id"] for r in conn.execute("SELECT id, name FROM debts")}

    for m in preview["months"]:
        mnum = m["month"]
        ex = conn.execute("SELECT * FROM months WHERE year=? AND month=?", (year, mnum)).fetchone()
        n_items = conn.execute("SELECT COUNT(*) FROM items WHERE month_id=?", (ex["id"],)).fetchone()[0] if ex else 0
        strat = strategies.get(str(mnum)) or strategies.get(mnum) or "skip"
        if ex and strat == "skip" and (n_items or ex["gross"] or ex["living_budget"] or ex["note"]):
            summary["months_skipped"].append(mnum)
            continue
        if ex:
            snapshot["months"].append({"id": ex["id"], "gross": ex["gross"], "living_budget": ex["living_budget"],
                                       "note": ex["note"]})
            mid = ex["id"]
            if strat == "replace" and n_items:
                for it in conn.execute("SELECT * FROM items WHERE month_id=?", (mid,)):
                    snapshot["deleted_items"].append(dict(it))
                conn.execute("DELETE FROM items WHERE month_id=?", (mid,))
                summary["months_replaced"] += 1
            elif n_items:
                summary["months_merged"] += 1
            else:
                summary["months_created"] += 1
            if strat != "merge":
                conn.execute("UPDATE months SET gross=?, living_budget=? WHERE id=?",
                             (m["fields"]["gross"], m["fields"]["living"], mid))
        else:
            cur = conn.execute("INSERT INTO months(year, month, gross, living_budget, import_batch) VALUES(?,?,?,?,?)",
                               (year, mnum, m["fields"]["gross"], m["fields"]["living"], batch))
            mid = cur.lastrowid
            summary["months_created"] += 1
        existing_keys = {(r["kind"], _norm(r["label"])) for r in conn.execute(
            "SELECT kind, label FROM items WHERE month_id=?", (mid,))}

        existing_cells={r[0] for r in conn.execute(
            "SELECT source_ref FROM items WHERE month_id=? AND source_ref!=''", (mid,))}
        existing_targets={r[0] for r in conn.execute(
            "SELECT account_id FROM items WHERE month_id=? AND kind='reserve_alloc'",(mid,))}

        def insert(kind, label, amount, sref, marker="", note="", pay_day=None, account=None, recurring=1,
                   category="", details=None):
            key = (kind, _norm(label))
            if (key in existing_keys or f"{m['sheet']}!{sref}" in existing_cells
                    or (kind=="reserve_alloc" and account in existing_targets)):
                summary["ignored"] += 1
                return
            # Jämför med rader som fanns före importen. Två olika celler kan ha samma namn.
            sk = series.get(key)
            if not sk:
                sk = series[key] = new_series()
            conn.execute("INSERT INTO items(month_id, kind, label, category, budget, marker, note, pay_day, "
                         "account_id, recurring, source_ref, series_key, import_batch, method) "
                         "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (mid, kind, label, category, amount, marker, note, pay_day, account, recurring,
                          f"{m['sheet']}!{sref}", sk, batch, "autogiro" if kind in ("autogiro", "savings_transfer") else ""))
            if kind=="debt_payment" and details:
                iid=conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                name=details.get("debt")
                did=debts.get(_norm(name)) if name else None
                if name and not did:
                    did=conn.execute("INSERT INTO debts(name) VALUES(?)",(name,)).lastrowid
                    debts[_norm(name)]=did
                    snapshot["created_debts"].append(did)
                conn.execute("UPDATE items SET debt_id=?,amort=?,interest=? WHERE id=?",
                             (did, details.get("amort"),details.get("interest"),iid))
            summary["items"] += 1

        for kind, it in _resolve_items(m, decisions):
            acc = tx_ if kind == "reserve_payment" else None
            if kind=="reserve_payment" and "purpose" in it:
                row=conn.execute("SELECT id FROM accounts WHERE kind='reserve' AND purpose=? AND name=? AND archived=0",
                                 (it["purpose"],it["reserve_name"])).fetchone()
                acc=row[0] if row else reserve_id(conn,it["purpose"])
                if not row and it["reserve_name"] and it["purpose"]=="other":
                    acc=conn.execute("INSERT INTO accounts(name,kind,purpose) VALUES(?,'reserve','other')",
                                     (it["reserve_name"][:80],)).lastrowid
                    snapshot.setdefault("new_reserves",[]).append(acc)
                if not acc:
                    raise ImportFailure("Skapa motsvarande reservkonto innan importen.")
            if kind=="reserve_alloc":
                acc=reserve_id(conn,"other")
                if not acc:
                    acc=conn.execute("INSERT INTO accounts(name,kind,purpose) VALUES('Övriga reserver','reserve','other')").lastrowid
                    snapshot["created_reserve"]=acc
            insert(kind, it["label"], it["amount"], it["ref"], it["marker"],
                   it["info"], pay_day_of(it["info"]) if it["group"] == "income" else None, acc,
                   0 if kind in ("reserve_payment", "card_invoice") else 1,
                   {"income": "Inkomst", "fixed": "Fasta räkningar", "subs": "Abonnemang",
                    "autogiro": "Autogiro", "review": "Granskad"}.get(it["group"], ""), it)
        if m["fields"]["transport"]:
            insert("reserve_alloc", "Transport", m["fields"]["transport"], m["field_refs"]["transport"], account=tr)
        if m["fields"]["tax"]:
            insert("reserve_alloc", "Fordonsskatt & linser", m["fields"]["tax"], m["field_refs"]["tax"], account=tx_)
        for f in preview["flags"]:
            if f["type"] == "outside_sum" and f["sheet"] == m["sheet"]:
                ch = decisions.get(f["id"])
                if ch in ("bill", "other_income"):
                    insert(ch, f["data"]["label"], f["data"]["amount"], f["ref"], recurring=0)
        for d in m["debts"]:
            key = _norm(d["label"])
            did = debts.get(key)
            if not did:
                did = conn.execute("INSERT INTO debts(name, kind) VALUES(?,?)", (d["label"], _debt_kind(d["label"]))).lastrowid
                debts[key] = did
                snapshot["created_debts"].append(did)
            prev = conn.execute("SELECT * FROM debt_balances WHERE debt_id=? AND year=? AND month=?",
                                (did, year, mnum)).fetchone()
            if prev and strat == "merge":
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
        for (c, r), cell in sorted(sh["cells"].items(), key=lambda x: (x[0][1], x[0][0]))[:MAX_SUPP_CELLS]:
            v = cell["v"]
            cells.append({"ref": ref(c, r), "c": c, "r": r, "v": v if isinstance(v, (int, float, str)) or v is None else str(v),
                          "f": cell["f"]})
        meta = {"cells": cells, "notes": [f["text"] for f in keep_notes if f["sheet"] == name]}
        conn.execute("INSERT INTO supplementary_sheets(import_batch, name, cells) VALUES(?,?,?)",
                     (batch, name, json.dumps(meta, ensure_ascii=False)))
    summary["unmapped"] = len(preview["unmapped"])
    summary["flags"] = len(preview["flags"])
    snapshot["after"] = import_state(conn, year)
    if snapshot["deleted_items"]:
        snapshot["replace_state"] = item_state(conn, year)
    snapshot["items"] = [dict(r) for r in conn.execute("SELECT * FROM items WHERE import_batch=?", (batch,))]
    conn.execute("UPDATE import_batches SET snapshot=?, summary=? WHERE id=?",
                 (json.dumps(snapshot), json.dumps(summary), batch))
    audit(conn, "import", f"batch {batch} {preview['filename']} {summary}")
    return batch, summary


def item_state(conn, year):
    from .planning import digest
    return digest([list(r) for r in conn.execute(
        "SELECT i.* FROM items i JOIN months mo ON mo.id=i.month_id WHERE mo.year=? ORDER BY i.id", (year,))])


def import_state(conn, year):
    """Stoppa ångra om andra ändringar annars kan skrivas över."""
    from .planning import digest
    return digest([[list(r) for r in conn.execute(sql, (year,))] for sql in (
        "SELECT * FROM months WHERE year=? ORDER BY id",
        "SELECT * FROM debt_balances WHERE year=? ORDER BY id",
        "SELECT * FROM debts WHERE id IN (SELECT debt_id FROM debt_balances WHERE year=?) ORDER BY id")])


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
    for old in snap["items"]:
        row = conn.execute("SELECT * FROM items WHERE id=? AND import_batch=?", (old["id"], batch)).fetchone()
        if row and all(row[k]==old.get(k) for k in row.keys()):
            conn.execute("DELETE FROM items WHERE id=?", (old["id"],))
    conn.execute("UPDATE items SET import_batch=NULL WHERE import_batch=?", (batch,))
    for aid in snap.get("new_reserves",[]):
        conn.execute("DELETE FROM accounts WHERE id=? AND NOT EXISTS(SELECT 1 FROM items WHERE account_id=accounts.id)",(aid,))
    if snap.get("created_reserve"):
        conn.execute("DELETE FROM accounts WHERE id=? AND NOT EXISTS(SELECT 1 FROM items WHERE account_id=accounts.id)",
                     (snap["created_reserve"],))
    conn.execute("DELETE FROM debt_balances WHERE import_batch=?", (batch,))
    for it in snap.get("deleted_items", []):
        cols = list(it.keys())
        if conn.execute("SELECT id FROM items WHERE id=?", (it["id"],)).fetchone():
            raise ImportFailure("En senare post använder samma radnummer. Ångra stoppades.")
        conn.execute(f"INSERT INTO items({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})",
                     [it[c] for c in cols])
    for db_ in snap.get("debt_balances", []):
        cols = list(db_.keys())
        conn.execute(f"INSERT OR REPLACE INTO debt_balances({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})",
                     [db_[c] for c in cols])
    for m in snap.get("months", []):
        conn.execute("UPDATE months SET gross=?, living_budget=?, note=? WHERE id=?",
                     (m["gross"], m["living_budget"], m["note"], m["id"]))
    conn.execute("DELETE FROM months WHERE import_batch=? AND id NOT IN (SELECT month_id FROM items)", (batch,))
    conn.execute("UPDATE months SET import_batch=NULL WHERE import_batch=?", (batch,))
    for did in snap.get("created_debts", []):
        if not conn.execute("SELECT 1 FROM debt_balances WHERE debt_id=? UNION SELECT 1 FROM items WHERE debt_id=?",
                            (did, did)).fetchone():
            conn.execute("DELETE FROM debts WHERE id=?", (did,))
    conn.execute("DELETE FROM supplementary_sheets WHERE import_batch=?", (batch,))
    conn.execute("UPDATE import_batches SET undone=1 WHERE id=?", (batch,))
    audit(conn, "import_undo", f"batch {batch}")
