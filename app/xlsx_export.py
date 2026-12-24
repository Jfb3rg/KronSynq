"""Export till riktig XLSX i referensstrukturen (19 blad), med formler och sparade resultat."""
import json

import openpyxl
from openpyxl.styles import Font, PatternFill

from . import calc, money
from .xlsx_util import save_with_cache

SHEET_ORDER = ["ÄNDRA!!"] + [str(i) for i in range(1, 13)] + ["Blad2", "ÅRS Ekonomi", "Spar1", "Underhållstöd",
                                                              "Unerhåll uträkning avdrag", "Blad1"]
FIXED_ROWS = list(range(2, 14)) + list(range(16, 33))
INCOME_ROWS = list(range(4, 15))
SUB_ROWS = list(range(2, 31))
DEBT_ROWS = list(range(2, 16))
AG_ROWS = list(range(20, 31))
BOLD = Font(bold=True)
CTRL = PatternFill("solid", fgColor="EEF2F7")


def kr(ore):
    if ore is None:
        return None
    v = money.to_kr(ore)
    return int(v) if v == int(v) else float(v)


def _fill(ws, rows, lab_col, val_col, entries, marker_col=None, info_col=None, method_col=None):
    """Fyll rader; överskott slås ihop i sista raden så att summan alltid stämmer."""
    if len(entries) > len(rows):
        # Slå aldrig ihop kreditköp med direktbetalningar i samma summarad.
        split = len(rows) - 1
        if method_col and len({e["method"] == "kreditkort" for e in entries[split:]}) > 1:
            split -= 1
        head = entries[:split]
        for credit in (False, True):
            group = [e for e in entries[split:] if (e.get("method") == "kreditkort") == credit]
            if group:
                label = "Övriga kreditköp" if credit else "Övrigt"
                head.append({"label": f"{label} ({len(group)} poster)", "amount": sum(e["amount"] for e in group),
                             "method": "kreditkort" if credit else "", "marker": "", "info": ""})
        entries = head
    for r, e in zip(rows, entries):
        if e.get("kind") == "savings_transfer":
            ws[f"Q{r}"] = "Sparande"
        if e.get("kind") == "debt_payment":
            ws[f"R{r}"] = "Lånebetalning"
            ws[f"S{r}"], ws[f"T{r}"] = kr(e["amort"]), kr(e["interest"])
            ws[f"U{r}"] = e["debt"]
            ws[f"U{r}"].data_type = "s"
        ws[f"{lab_col}{r}"] = e["label"]
        ws[f"{lab_col}{r}"].data_type = "s"
        ws[f"{val_col}{r}"] = kr(e["amount"])
        if method_col and e.get("method"):
            ws[f"{method_col}{r}"] = e["method"]
        if marker_col and e.get("marker"):
            ws[f"{marker_col}{r}"] = e["marker"]
            ws[f"{marker_col}{r}"].data_type = "s"
        if info_col and e.get("info"):
            ws[f"{info_col}{r}"] = e["info"]
            ws[f"{info_col}{r}"].data_type = "s"


def build(conn, year):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name in SHEET_ORDER:
        wb.create_sheet(name)
    accounts = calc.accounts_by_id(conn)
    supp = {}
    b = conn.execute("SELECT id FROM import_batches WHERE undone=0 AND year=? ORDER BY id DESC LIMIT 1",
                     (year,)).fetchone()
    if b:
        for r in conn.execute("SELECT name, cells FROM supplementary_sheets WHERE import_batch=?", (b["id"],)):
            supp[r["name"]] = json.loads(r["cells"])

    debts = [dict(d) for d in conn.execute("SELECT * FROM debts WHERE archived=0 ORDER BY id")]
    ledgers = {d["id"]: calc.debt_ledger(conn, d["id"]) for d in debts}

    for m in range(1, 13):
        ws = wb[str(m)]
        mo, items = calc.load_month(conn, year, m)
        ws["B2"], ws["B15"], ws["B18"], ws["B19"] = "Bruttolön", "Summa nettoinkomster", "Summa räkningar", "Kvar efter räkningar"
        ws["B20"], ws["B21"], ws["B22"], ws["B23"] = "Levnadsbudget", "Disponibelt", "Transport", "Skattereserv (fordonsskatt och linser)"
        ws["B24"], ws["B26"], ws["B27"], ws["B29"] = "Extra sparutrymme", "Delsumma fasta + abonnemang", "Delsumma autogiro", "Totalsumma räkningar"
        ws["G1"], ws["K1"], ws["N1"], ws["N19"] = "Fasta räkningar", "Abonnemang", "Skuldsaldon", "Autogiro"
        ws["G33"], ws["K31"], ws["N31"] = "Summa fasta", "Summa abonnemang", "Summa autogiro"
        ws["G14"], ws["G15"] = "Fordonsskatt (betald ur reserv)", "Kreditkortsfaktura / övrigt ur reserv"
        if mo:
            ws["C2"] = kr(mo["gross"])
            ws["C20"] = kr(mo["living_budget"])

            ws["Q1"], ws["R1"] = "Typ för autogiro", "Typ för fast utgift"
            ws["S1"], ws["T1"], ws["U1"] = "Amortering", "Ränta", "Lånenamn"
            for col, group in zip(("AA", "AB", "AC"), ("fasta", "abonnemang", "autogiro")):
                ws[f"{col}1"] = "Betalsätt " + group
                ws.column_dimensions[col].width = 24
            def ent(kinds):
                return [{"kind":i["kind"], "method":i["method"], "amort":i["amort"], "interest":i["interest"],
                         "debt": next((d["name"] for d in debts if d["id"]==i["debt_id"]), ""),
                         "label": i["label"], "amount": calc.eff(i), "marker": i["marker"] or "",
                         "info": i["note"] or (f"{i['pay_day']}:e" if i["pay_day"] else "")}
                        for i in items if i["kind"] in kinds]
            _fill(ws, INCOME_ROWS, "B", "C", ent(calc.INCOME_KINDS), info_col="D")
            _fill(ws, FIXED_ROWS, "G", "H", ent(("bill", "debt_payment")), marker_col="F", method_col="AA")
            _fill(ws, SUB_ROWS, "K", "L", ent(("card_sub",)), marker_col="J", method_col="AB")
            _fill(ws, AG_ROWS, "N", "O", ent(("autogiro", "savings_transfer")), method_col="AC")
            tax_pay = lenses = 0
            extra = []
            for i in items:
                acc = accounts.get(i["account_id"]) or {}
                if i["kind"] == "reserve_payment" and acc.get("purpose")=="tax":
                    if calc.payment_class(i) == "lenses":
                        lenses += calc.eff(i)
                    else:
                        tax_pay += calc.eff(i)
                elif i["kind"] in ("reserve_payment","card_invoice"):
                    extra.append((i,acc))
            ws["H14"] = kr(tax_pay) if tax_pay else None
            ws["G15"], ws["H15"] = "Linser ur reserv", kr(lenses) if lenses else None
            if extra:
                for col,label in zip("WXYZ",("Övrig betalning","Belopp","Typ","Reservkonto")):
                    ws[col+"1"] = label
                for row,(i,acc) in enumerate(extra,2):
                    ws[f"W{row}"] = i["label"]
                    ws[f"W{row}"].data_type = "s"
                    ws[f"X{row}"] = kr(calc.eff(i))
                    if i["kind"]=="card_invoice":
                        ws[f"Y{row}"] = "Kreditkortsfaktura"
                    else:
                        ws[f"Y{row}"] = "Transport" if acc.get("purpose")=="transport" else "Övrig reserv"
                        ws[f"Z{row}"] = acc.get("name","Övriga reserver")
                        ws[f"Z{row}"].data_type = "s"
            tr = None  # tom C22 är inte samma sak som en vald nolla
            tax = other = 0
            for i in items:
                if i["kind"] == "reserve_alloc":
                    acc = accounts.get(i["account_id"]) or {}
                    if acc.get("purpose") == "tax":
                        tax += calc.eff(i)
                    elif acc.get("purpose") == "transport":
                        tr = (tr or 0) + calc.eff(i)
                    else:
                        other += calc.eff(i)
            if other:
                ws["B25"], ws["C25"] = "Övriga reserver", kr(other)
            ws["C22"], ws["C23"] = kr(tr), kr(tax)
            drow = []
            for d in debts:
                row = next((r for r in ledgers[d["id"]]["rows"] if (r["year"], r["month"]) == (year, m)), None)
                if row and row["closing"] is not None:
                    drow.append({"label": d["name"], "amount": row["closing"]})
            _fill(ws, DEBT_ROWS, "N", "O", drow)
            if mo["note"]:
                ws["B35"] = "Anteckning: " + mo["note"]
        # Summaformler. H14:H15 är betalningar ur reserv/kreditkort och ingår inte i H33 (ingen dubbelbelastning).
        ws["C15"] = "=SUM(C4:C14)"
        ws["H33"] = "=SUM(H2:H13)+SUM(H16:H32)"
        ws["L31"] = "=SUM(L2:L30)"
        ws["O31"] = "=SUM(O20:O30)"
        ws["C18"] = "=H33+L31+O31"
        ws["C29"] = "=H33+L31+O31"
        ws["C19"] = "=C15-C18"
        ws["C21"] = "=C19-C22-C23-C25" if ws["C25"].value is not None else "=C19-C22-C23"
        ws["C24"] = "=C21-C20"
        ws["C26"] = "=H33+L31"
        ws["C27"] = "=O31"
        for c in ("C15", "C18", "C19", "C21", "C24", "C26", "C27", "C29", "H33", "L31", "O31"):
            ws[c].font = BOLD
            ws[c].fill = CTRL
        for c, w in (("B", 30), ("G", 32), ("K", 24), ("N", 26), ("D", 14)):
            ws.column_dimensions[c].width = w

    ys = wb["ÅRS Ekonomi"]
    heads = ["Månad", "Nettoinkomster", "Räkningar", "Kvar efter räkningar", "Disponibelt", "Extra sparutrymme"]
    cols = ["C15", "C18", "C19", "C21", "C24"]
    for j, h in enumerate(heads):
        ys.cell(row=1, column=2 + j, value=h).font = BOLD
    names = ["Januari", "Februari", "Mars", "April", "Maj", "Juni", "Juli", "Augusti", "September", "Oktober",
             "November", "December"]
    for m in range(1, 13):
        ys.cell(row=m + 1, column=2, value=names[m - 1])
        for j, c in enumerate(cols):
            ys.cell(row=m + 1, column=3 + j, value=f"='{m}'!{c}")
    ys.cell(row=14, column=2, value="Året").font = BOLD
    for j in range(len(cols)):
        L = openpyxl.utils.get_column_letter(3 + j)
        ys.cell(row=14, column=3 + j, value=f"=SUM({L}2:{L}13)").font = BOLD
    ys.column_dimensions["B"].width = 14

    sp = wb["Spar1"]
    sp["B1"], sp["C1"], sp["D1"] = "Konto", "Typ", "Saldo"
    r = 2
    for a in accounts.values():
        if a["kind"] == "bank" or calc.simple_transport(conn, a):
            continue
        led = calc.account_ledger(conn, a["id"], (year, 12))
        sp.cell(row=r, column=2, value=a["name"]).data_type = "s"
        sp.cell(row=r, column=3, value=a["kind"])
        sp.cell(row=r, column=4, value=kr(led["balance"]) if led["balance"] is not None else "okänt")
        r += 1

    for name in ("ÄNDRA!!", "Blad2", "Underhållstöd", "Unerhåll uträkning avdrag", "Blad1"):
        ws = wb[name]
        if name in supp:
            for cell in supp[name]["cells"]:
                entry = ws.cell(row=cell["r"], column=cell["c"], value=cell["f"] or cell["v"])
                if entry.data_type == "f":
                    entry.data_type = "s"
        elif name == "ÄNDRA!!":
            ws["A1"] = f"Export från KronSynq, år {year}. Månadsbladen 1–12 följer referensstrukturen."
            ws["A2"] = "H14:H15 är betalningar ur reserv/kreditkortsfaktura och ingår inte i H33."
    if "ÅRS Ekonomi" in supp:
        ys["J1"] = "Ursprungligt underlag finns i appen (Import → Underlag)."
    return save_with_cache(wb)
