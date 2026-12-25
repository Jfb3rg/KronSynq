"""Hjälp för att skriva XLSX med sparade formelresultat (cache), så att filen läses korrekt även
av program som inte räknar om formler."""
import io
import re
import zipfile
from xml.sax.saxutils import escape

import openpyxl

from .formula import Evaluator, FormulaError, col_to_num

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
}
YES, NO, MIXED = "Ja", "Nej", "Blandat"
RESERVE_TYPES = {"other": "Övrig reserv", "transport": "Transport", "tax": "Fordonsskatt & linser"}
MERGED = "Sammanslaget"

NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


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
                v = ev.cell_value(ws.title, c.column, c.row)
            except (FormulaError, TypeError):
                continue
            if isinstance(v, float) and v.is_integer():
                v = int(v)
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


__all__ = ["META_COLUMNS", "MERGED", "YES", "NO", "MIXED", "RESERVE_TYPES", "clean_text", "save_with_cache", "inject_cached", "evaluate_workbook", "openpyxl"]
