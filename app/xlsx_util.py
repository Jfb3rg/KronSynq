"""Hjälp för att skriva XLSX med sparade formelresultat (cache), så att filen läses korrekt även
av program som inte räknar om formler."""
import io
import re
import zipfile
from xml.sax.saxutils import escape

import openpyxl

from .formula import Evaluator, FormulaError, col_to_num

NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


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
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("=") and (ws.title, c.coordinate) not in skip:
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


__all__ = ["save_with_cache", "inject_cached", "evaluate_workbook", "openpyxl"]
