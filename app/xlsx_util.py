"""Hjälp för att skriva XLSX med sparade formelresultat (cache), så att filen läses korrekt även
av program som inte räknar om formler."""
import calendar
import datetime
import io
import re
import zipfile
from xml.sax.saxutils import escape

import openpyxl

from .formula import Evaluator, FormulaError, col_to_num, plain

# Tecken som inte får finnas i XML 1.0. Tabb och radbrytning är tillåtna.
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

# Kolumner för tekniska uppgifter i egen export. Vid import söks rubrikerna, inte kolumnbokstäverna.
META_COLUMNS = {
    "pay_day": ("AD", "Utbetalningsdag"),
    "sav_name": ("AE", "Sparkonto"), "sav_kind": ("AF", "Sparkontotyp"), "sav_id": ("AG", "Sparkonto-id"),
    "pay_debt": ("AH", "Lån-id för betalning"), "bal_debt": ("AI", "Lån-id för saldo"),
    "alloc_label": ("AJ", "Avsättning"), "alloc_amount": ("AK", "Avsatt belopp"), "alloc_type": ("AL", "Reservtyp"),
    "alloc_name": ("AM", "Reservkonto för avsättning"), "alloc_id": ("AN", "Reservkonto-id för avsättning"),
    "pay_account": ("AO", "Reservkonto-id för betalning"),
    # AP–AR anger kontona för bladets egna celler (xlsx_import.MAIN_COLUMNS).
    "year": ("AS", "Exportår"),
    "rec_income": ("AT", "Återkommande inkomst eller avsättning"), "rec_fixed": ("AU", "Återkommande fast utgift"),
    "rec_subs": ("AV", "Återkommande abonnemang"), "rec_autogiro": ("AW", "Återkommande autogiro"),
    "rec_alloc": ("AX", "Återkommande avsättning per konto"), "rec_extra": ("AY", "Återkommande övrig betalning"),
    # Rader som inte ryms i mallen summeras på en samlingsrad. Här finns varje delpost.
    "merged": ("AZ", "Samlingsrad"), "part_of": ("BA", "Delpost till samlingsrad"), "part_label": ("BB", "Delpost"),
    "part_amount": ("BC", "Delpostens belopp"), "part_kind": ("BD", "Delpostens typ"),
    "part_method": ("BE", "Delpostens betalsätt"), "part_rec": ("BF", "Återkommande delpost"),
    "part_amort": ("BG", "Delpostens amortering"), "part_interest": ("BH", "Delpostens ränta"),
    "part_debt": ("BI", "Delpostens lån"), "part_debt_id": ("BJ", "Delpostens lån-id"),
    "part_acc": ("BK", "Delpostens konto"), "part_acc_kind": ("BL", "Delpostens kontotyp"),
    "part_acc_id": ("BM", "Delpostens konto-id"), "part_day": ("BN", "Delpostens dag"),
    "part_marker": ("BO", "Delpostens symbol"), "part_note": ("BP", "Delpostens anteckning"),
    # Rubriken visar också att filen anger betalsätt för H14 och H15 (kolumn AA). Äldre exporter saknar båda.
    "method_extra": ("BQ", "Betalsätt övrig betalning"),
    # Autogiro dras vid månadens början eller på ett valt datum. Äldre exporter saknar uppgiften.
    "debit_fixed": ("BR", "Dragning fast utgift"), "debit_subs": ("BS", "Dragning abonnemang"),
    "debit_autogiro": ("BT", "Dragning autogiro"), "debit_extra": ("BU", "Dragning övrig betalning"),
    "part_debit": ("BV", "Delpostens dragning"),
    # Namnet avslöjar inte alltid om en inkomst är lön, bidrag eller övrigt. Äldre exporter saknar uppgiften.
    "income_kind": ("BW", "Inkomsttyp"),
    "tab_subs": ("BX", "Flik för abonnemang"), "tab_fixed": ("BY", "Flik för fast utgift"),
    "tab_autogiro": ("BZ", "Flik för autogiro"), "part_tab": ("CA", "Delpostens flik"),
}
DEBIT_START = "Från månadens början"
_DEBIT = re.compile(r"(\d{4}-\d{2}-\d{2})(?:, ursprungligen dag (\d{1,2}))?")
YES, NO, MIXED = "Ja", "Nej", "Blandat"
RESERVE_TYPES = {"other": "Övrig reserv", "transport": "Transport", "tax": "Fordonsskatt & linser"}
MERGED = "Sammanslaget"

NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _anchor(date, day):
    """Ursprunglig dag när en kort månad har dragit in datumet, till exempel dag 31 den 28 februari. Annars None."""
    last = calendar.monthrange(date.year, date.month)[1]
    return day if day and date.day == last < day <= 31 else None


def debit_text(item):
    """Dragningsregeln för en autogiropost, som text i exporten."""
    if not item["due_date"]:
        return DEBIT_START
    day = _anchor(datetime.date.fromisoformat(item["due_date"]), item["anchor_day"])
    return item["due_date"] + (f", ursprungligen dag {day}" if day else "")


def read_debit(text):
    """(ISO-datum eller None, ursprunglig dag eller None) från exportens text. ValueError om det inte är någon regel."""
    text = " ".join(text.split())
    if text.casefold() == DEBIT_START.casefold():
        return None, None
    m = _DEBIT.fullmatch(text)
    date = datetime.date.fromisoformat(m.group(1)) if m else None
    if not date or not 1900 <= date.year <= 2200:
        raise ValueError("Ingen dragningsregel")
    return date.isoformat(), _anchor(date, int(m.group(2) or 0))


def move_years(date, day, years):
    """Flytta ISO-datumet ett antal år. Dag 29–31 kommer tillbaka när månaden är lång nog."""
    old = datetime.date.fromisoformat(date)
    day, year = day or old.day, old.year + years
    new = datetime.date(year, old.month, min(day, calendar.monthrange(year, old.month)[1]))
    return new.isoformat(), _anchor(new, day)


def clean_text(value):
    """Ta bort osynliga tecken som inte kan sparas i XLSX."""
    return _ILLEGAL.sub("", value)


def evaluate_workbook(wb, skip=()):
    """Beräkna alla formler i en openpyxl-arbetsbok. Returnerar {bladnamn: {ref: värde}}."""
    def get(sheet, c, r):
        if sheet not in wb.sheetnames:
            raise FormulaError("blad saknas")
        return wb[sheet].cell(row=r, column=c).value
    ev = Evaluator(get)
    out = {}
    for ws in wb.worksheets:
        vals = {}
        # Bara egna formler. En gles arbetsbok kan ha sista cellen långt utanför tabellen.
        # Utvärderingen kan skapa tomma referensceller, så ta en ögonblicksbild först.
        for c in list(ws._cells.values()):
            if c.data_type != "f" or (ws.title, c.coordinate) in skip:
                continue
            try:
                v = plain(ev.cell_value(ws.title, c.column, c.row))
            except (FormulaError, TypeError):
                continue
            vals[c.coordinate] = v
        out[ws.title] = vals
    return out


def _sheet_files(z):
    wbx = z.read("xl/workbook.xml").decode("utf-8")
    rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    target = {m.group(1): m.group(2) for m in re.finditer(r'<Relationship[^>]*Id="([^"]+)"[^>]*Target="([^"]+)"', rels)}
    target.update({m.group(2): m.group(1) for m in re.finditer(r'<Relationship[^>]*Target="([^"]+)"[^>]*Id="([^"]+)"', rels)})
    out = {}
    for m in re.finditer(r'<sheet\b[^>]*/>', wbx):
        tag = m.group(0)
        name = re.search(r'name="([^"]*)"', tag).group(1)
        rid = re.search(r'r:id="([^"]*)"|id="([^"]*)"', tag)
        rid = rid.group(1) or rid.group(2)
        t = target.get(rid, "")
        t = t.lstrip("/")
        if not t.startswith("xl/"):
            t = "xl/" + t
        from html import unescape
        out[unescape(name)] = t
    return out


def inject_cached(data, values):
    """Sätt in sparade resultat (<v>) för formelceller. values: {blad: {ref: tal}}."""
    zin = zipfile.ZipFile(io.BytesIO(data))
    files = _sheet_files(zin)
    by_file = {files[s]: v for s, v in values.items() if s in files}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            raw = zin.read(info.filename)
            if info.filename in by_file:
                vals = by_file[info.filename]
                xml = raw.decode("utf-8")

                def rep(m):
                    r = m.group(1)
                    if r not in vals:
                        return m.group(0)
                    v = vals[r]
                    attrs = m.group(2) or ""
                    if isinstance(v, str):
                        attrs = re.sub(r'\st="[^"]*"', "", attrs) + ' t="str"'
                        return f'<c r="{r}"{attrs}><f>{m.group(3)}</f><v>{escape(v)}</v></c>'
                    return f'<c r="{r}"{attrs}><f>{m.group(3)}</f><v>{v}</v></c>'
                xml = re.sub(r'<c r="([A-Z]+\d+)"([^>]*)><f>(.*?)</f>(?:<v\s*/>|<v></v>|<v>[^<]*</v>)?</c>', rep, xml)
                raw = xml.encode("utf-8")
            zout.writestr(info, raw)
    return out.getvalue()


def save_with_cache(wb, skip=()):
    buf = io.BytesIO()
    wb.save(buf)
    return inject_cached(buf.getvalue(), evaluate_workbook(wb, skip))


def col(c):
    return col_to_num(c)


__all__ = ["META_COLUMNS", "MERGED", "YES", "NO", "MIXED", "RESERVE_TYPES", "DEBIT_START", "debit_text", "read_debit", "move_years", "clean_text", "save_with_cache", "inject_cached", "evaluate_workbook", "openpyxl"]
