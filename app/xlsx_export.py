"""Export till riktig XLSX i referensstrukturen (19 blad), med formler och sparade resultat."""
import json

import openpyxl
from openpyxl.styles import Font, PatternFill

from . import calc, money
from .formula import Evaluator, FormulaError, plain
from .xlsx_import import (EXPORT_HEAD, LENSES, MAIN_COLUMNS, METHOD_COLUMNS, OWN_LABELS, RESERVE_PART_CLASS, VEHICLE_TAX,
                          merge_group, payment_type)
from .xlsx_util import MERGED, META_COLUMNS, MIXED, NO, RESERVE_TYPES, YES, clean_text, debit_text, save_with_cache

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


CLEANED = "Osynliga tecken togs bort i exporten"
NOTE = "Skillnad i exporten: "
RESERVE_HELP = "H14:H15 är betalningar ur reserv/kreditkortsfaktura och ingår inte i H33."
MAX_LISTED = 30  # celler per blad som räknas upp i bladet ÄNDRA!!
META = {key: col for key, (col, _) in META_COLUMNS.items()}
RESERVE_PARTS = dict(zip((14, 15), RESERVE_PART_CLASS))  # nycklar som importen känner igen


def _text(ws, cref, value, bad=None):
    """Skriv text som aldrig tolkas som formel. Tecken som Excel inte kan spara tas bort och redovisas."""
    value = "" if value is None else str(value)
    clean = clean_text(value)
    if clean != value and bad is not None:
        bad.append(f"{ws.title}!{cref}")
    ws[cref] = clean
    if clean:
        ws[cref].data_type = "s"


def _recurring(values):
    """Ja, Nej eller Blandat för en cell som kan vara summan av flera poster."""
    values = {bool(v) for v in values}
    return None if not values else MIXED if len(values) > 1 else YES if values.pop() else NO


def _debit(items):
    """Dragningsregeln för en eller flera poster. None om ingen av dem dras automatiskt."""
    rules = {i.get("debit") for i in items}
    return MIXED if len(rules) > 1 else rules.pop()


def _fill(ws, rows, lab_col, val_col, entries, marker_col=None, info_col=None, method_col=None, bad=None,
          group="", rec=None, parts=None, debit=None):
    """Fyll rader. Överskott slås ihop på samlingsrader så att summan alltid stämmer.

    Varje samlingsrad får en nyckel. Delposterna läggs i parts och skrivs i egna kolumner, så att lån, konton och
    övriga uppgifter finns kvar vid återimport.
    """
    if len(entries) > len(rows):
        # En summerad rad måste ha samma effekt på sparande, autogiro och kreditköp.
        def group_key(e):
            return merge_group(e, bool(method_col))

        split = len(rows) - 1
        while split + len({group_key(e) for e in entries[split:]}) > len(rows):
            split -= 1
        head = entries[:split]
        groups = {}
        for e in entries[split:]:
            groups.setdefault(group_key(e), []).append(e)
        number = 0
        for (saving, method), members in groups.items():
            if len(members) == 1:
                head.append(members[0])  # en ensam post ryms på raden som den är
                continue
            number += 1
            key = f"{group}#{number}"
            parts.extend((key, e) for e in members)
            label = "Övrigt sparande" if saving else "Övriga kreditköp" if method == "kreditkort" else "Övrigt"
            kind = "savings_transfer" if saving else "autogiro" if method_col == "AC" else ""
            head.append({"label": f"{label} ({len(members)} poster)", "amount": sum(e["amount"] for e in members),
                         "method": method, "kind": kind, "marker": "", "info": "", "key": key,
                         "debit": _debit(members),
                         "meta": {"bal_debt": MERGED} if any("bal_debt" in e.get("meta", {}) for e in members) else {}})
        entries = head
    for r, e in zip(rows, entries):
        if e.get("kind") == "savings_transfer":
            ws[f"Q{r}"] = "Sparande"
        if e.get("kind") == "autogiro":
            ws[f"Q{r}"] = "Autogiro"
        if e.get("kind") == "debt_payment":
            ws[f"R{r}"] = "Lånebetalning"
            ws[f"S{r}"], ws[f"T{r}"] = kr(e["amort"]), kr(e["interest"])
            _text(ws, f"U{r}", e["debt"], bad)
        for key, value in e.get("meta", {}).items():
            if isinstance(value, int):
                ws[f"{META[key]}{r}"] = value
            elif value:
                _text(ws, f"{META[key]}{r}", value, bad)
        if e.get("key"):
            cell = ws[f"{META['merged']}{r}"]  # fasta räkningar och abonnemang kan ha samlingsrad på samma rad
            cell.value = ", ".join(filter(None, (cell.value, e["key"])))
        elif rec and e.get("recurring") is not None:
            ws[f"{META[rec]}{r}"] = _recurring([e["recurring"]])
        if debit and e.get("debit"):
            ws[f"{META[debit]}{r}"] = e["debit"]
        _text(ws, f"{lab_col}{r}", e["label"], bad)
        ws[f"{val_col}{r}"] = kr(e["amount"])
        if method_col and e.get("method"):
            ws[f"{method_col}{r}"] = e["method"]
        if marker_col and e.get("marker"):
            _text(ws, f"{marker_col}{r}", e["marker"], bad)
        if info_col and e.get("info"):
            _text(ws, f"{info_col}{r}", e["info"], bad)


def _write_parts(ws, parts, bad):
    for row, (key, e) in enumerate(parts, 2):
        meta = e.get("meta", {})
        for name, value in (("part_of", key), ("part_label", e["label"]), ("part_kind", calc.KIND_LABEL.get(e.get("kind"))),
                            ("part_method", e.get("method")), ("part_debt", e.get("debt")),
                            ("part_debt_id", meta.get("pay_debt") or meta.get("bal_debt")),
                            ("part_acc", meta.get("sav_name")), ("part_acc_kind", meta.get("sav_kind")),
                            ("part_acc_id", meta.get("sav_id")), ("part_marker", e.get("marker")),
                            ("part_note", e.get("note")), ("part_debit", e.get("debit")),
                            ("part_tab", e.get("payment_group"))):
            if value:
                _text(ws, f"{META[name]}{row}", value, bad)
        for name, value in (("part_amount", kr(e["amount"])), ("part_amort", kr(e.get("amort"))),
                            ("part_interest", kr(e.get("interest"))), ("part_day", meta.get("pay_day"))):
            if value is not None:
                ws[f"{META[name]}{row}"] = value
        if e.get("recurring") is not None:
            ws[f"{META['part_rec']}{row}"] = _recurring([e["recurring"]])


def _reserve_cell(ws, row, items, parts):
    """Skriver H14 eller H15. Cellen kan vara summan av flera betalningar.

    Ett gemensamt betalsätt står i kolumn AA och dragningsregeln i en egen kolumn. Skiljer de sig redovisas varje
    betalning som delpost, så att till exempel autogiro och manuell betalning hålls isär vid återimport.
    Returnerar vad som skiljer sig, eller None.
    """
    total = sum(e["amount"] for e in items)
    ws[f"H{row}"] = kr(total) if total else None
    if not total:
        return None
    methods, debit = {e["method"] or "" for e in items}, _debit(items)
    ws[f"{METHOD_COLUMNS['fixed'][0]}{row}"] = MIXED if len(methods) > 1 else methods.pop() or None
    ws[f"{META['debit_fixed']}{row}"] = debit
    if MIXED not in (ws[f"{METHOD_COLUMNS['fixed'][0]}{row}"].value, debit):
        return None
    key = RESERVE_PARTS[row]
    cell = ws[f"{META['merged']}{row}"]
    cell.value = ", ".join(filter(None, (cell.value, key)))
    parts.extend((key, e) for e in items)
    return "betalsätt" if ws[f"{METHOD_COLUMNS['fixed'][0]}{row}"].value == MIXED else "dragningsdatum"


def _merged_note(sheet, title, parts):
    loans = sum(e.get("kind") == "debt_payment" for _, e in parts)
    text = f"Blad {sheet}, {title}: {len(parts)} poster ryms inte på egna rader och visas som samlingsrad"
    if loans:
        text += f", varav {loans} {'lånebetalning' if loans == 1 else 'lånebetalningar'} med lån, ränta och amortering"
    return text + f". Delposterna finns i kolumn {META['part_of']}–{META['part_note']} och {META['part_debit']}."


def _supplementary(wb, supp, bad):
    """Återskapar kompletterande blad med värden. Returnerar vad som skiljer sig från underlaget."""
    notes = []
    left = [f"'{name}' ({len(sh['cells'])} celler)" for name, sh in supp.items() if name not in SHEET_ORDER]
    if left:
        notes.append(f"Dessa blad följer inte med: {', '.join(left)}. De finns kvar i appen under Importhistorik.")
    for name in ("Spar1", "ÅRS Ekonomi"):
        if supp.get(name, {}).get("cells"):
            notes.append(f"Bladet {name} är uppbyggt på nytt från appens uppgifter. Det importerade underlaget finns i appen.")
    index = {name: {(c["c"], c["r"]): c for c in sh["cells"]} for name, sh in supp.items()}

    def raw(sheet, c, r):
        if sheet not in index:
            raise FormulaError(f"Bladet {sheet} hör inte till underlaget")
        cell = index[sheet].get((c, r))
        if not cell:
            return None
        return cell["f"] if cell["f"] and cell["v"] in (None, cell["f"]) else cell["v"]
    evaluator = Evaluator(raw)  # läser bara sparade celler, aldrig länkar eller andra filer

    for name in ("ÄNDRA!!", "Blad2", "Underhållstöd", "Unerhåll uträkning avdrag", "Blad1"):
        ws, computed, unknown = wb[name], [], []
        for cell in supp.get(name, {}).get("cells", ()):
            value = cell["v"]
            if cell["f"]:
                if value in (None, cell["f"]):
                    try:
                        value = plain(evaluator.cell_value(name, cell["c"], cell["r"]))
                    except (FormulaError, RecursionError, TypeError):
                        value = cell["f"]
                shown = cell["f"] if len(cell["f"]) <= 60 else cell["f"][:57] + "…"
                if value == cell["f"]:
                    unknown.append(f"{cell['ref']} ({shown[1:]})")
                else:
                    computed.append(f"{cell['ref']} ({shown[1:]} = {value})")
            if isinstance(value, str):
                if name == "ÄNDRA!!" and value.startswith((CLEANED, NOTE, EXPORT_HEAD, RESERVE_HELP)):
                    continue  # texter från en tidigare export skrivs på nytt
                if clean_text(value) != value:
                    bad.append(f"{name}!{cell['ref']}")
                    value = clean_text(value)
            entry = ws.cell(row=cell["r"], column=cell["c"], value=value)
            if entry.data_type == "f":
                entry.data_type = "s"
        for cells, text in ((computed, "formler är ersatta med sina värden"),
                            (unknown, "formler saknar känt resultat och visas som text")):
            if cells:
                more = f" och {len(cells) - MAX_LISTED} till" if len(cells) > MAX_LISTED else ""
                notes.append(f"Blad {name}, {text}: {', '.join(cells[:MAX_LISTED])}{more}.")
    return notes


def _reserve_type(purpose):
    if (purpose or "").startswith("other:"):
        return RESERVE_TYPES["other"] + " · " + purpose[6:]
    return RESERVE_TYPES.get(purpose, RESERVE_TYPES["other"])


def _label(item):
    """En äldre import kan ha sparat exportens gamla rubrik som namn. Den sa betald även om posten var obetald."""
    return OWN_LABELS.get(item["label"].strip().lower(), item["label"])


def _in_main_cells(item):
    """H14 och H15 är skatt eller linser. En oklar post på samma konto behåller sin egen etikett."""
    return bool(item["payment_class"]) or payment_type(item["label"]) in ("tax", "lenses") or \
        item["label"].strip().lower() in ("skatt", "skatten")


def _future_account(conn, account, year):
    """Kontot började användas först efter året. Utan startmånad avgör första posten eller avstämningen."""
    if account["opening_year"] or account["opening"] is not None:
        return False  # visible_in_year har redan prövat startmånaden
    first = conn.execute("SELECT MIN(year) FROM (SELECT m.year FROM items i JOIN months m ON m.id=i.month_id "
                         "WHERE i.account_id=? UNION ALL SELECT year FROM reserve_checks WHERE account_id=? "
                         "UNION ALL SELECT year FROM account_transfers WHERE ? IN (source,target) "
                         "UNION ALL SELECT CAST(substr(valued_on,1,4) AS INTEGER) FROM investment_values WHERE account_id=?)",
                         (account["id"],) * 4).fetchone()[0]
    return first is not None and first > year


def build(conn, year):
    return build_with_warnings(conn, year)[0]


def build_with_warnings(conn, year):
    """Returnerar (filens innehåll, varningar om borttagna tecken). Varningarna står även på bladet ÄNDRA!!."""
    return build_report(conn, year)[:2]


def build_report(conn, year):
    """Returnerar (filens innehåll, varningar, skillnader mot appen och underlaget). Allt står på bladet ÄNDRA!!."""
    bad, notes = [], []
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

    # Arkiverade lån hör till historiken och tas med de månader som har uppgifter. Aktiva lån går först.
    debts = [dict(d) for d in conn.execute("SELECT * FROM debts ORDER BY archived, id")]
    debt_names = {d["id"]: d["name"] for d in debts}
    # Bladets egna celler gäller ett enda konto. Andra konton av samma typ redovisas var för sig.
    # Utgå från exportåret så att ett senare kontobyte inte flyttar äldre belopp till C25.
    primary = {
        p: min((a["id"] for a in accounts.values() if a["kind"] == "reserve" and a["purpose"] == p
                and not calc.archived_in_year(conn, a, year)), default=None)
        for p in ("transport", "tax")
    }
    ledgers = {d["id"]: calc.debt_ledger(conn, d["id"]) for d in debts}

    for m in range(1, 13):
        ws = wb[str(m)]
        mo, items = calc.load_month(conn, year, m)
        ws["B2"], ws["B15"], ws["B18"], ws["B19"] = "Bruttolön", "Summa nettoinkomster", "Summa räkningar", "Kvar efter räkningar"
        ws["B20"], ws["B21"], ws["B22"], ws["B23"] = "Levnadsbudget", "Disponibelt", "Transport", "Skattereserv (fordonsskatt och linser)"
        ws["B24"], ws["B26"], ws["B27"], ws["B29"] = "Extra sparutrymme", "Delsumma fasta + abonnemang", "Delsumma autogiro", "Totalsumma räkningar"
        ws["G1"], ws["K1"], ws["N1"], ws["N19"] = "Fasta räkningar", "Abonnemang", "Skuldsaldon", "Autogiro"
        ws["G33"], ws["K31"], ws["N31"] = "Summa fasta", "Summa abonnemang", "Summa autogiro"
        ws["G14"], ws["G15"] = VEHICLE_TAX, "Kreditkortsfaktura / övrigt ur reserv"
        if mo:
            ws["C2"] = kr(mo["gross"])
            ws["C20"] = kr(mo["living_budget"])

            ws["Q1"], ws["R1"] = "Typ för autogiro", "Typ för fast utgift"
            ws["S1"], ws["T1"], ws["U1"] = "Amortering", "Ränta", "Lånenamn"
            for col, group in zip(("AA", "AB", "AC"), ("fasta", "abonnemang", "autogiro")):
                ws[f"{col}1"] = "Betalsätt " + group
                ws.column_dimensions[col].width = 24
            for col, title in [*META_COLUMNS.values(), *MAIN_COLUMNS.values()]:
                ws[f"{col}1"] = title
                ws.column_dimensions[col].width = 24
            ws[f"{META['year']}2"] = year
            # C22 respektive C23, H14 och H15 gäller dessa konton.
            for row, (purpose, aid) in enumerate(primary.items(), 2):
                if aid:
                    ws[f"{MAIN_COLUMNS['main_type'][0]}{row}"] = RESERVE_TYPES[purpose]
                    _text(ws, f"{MAIN_COLUMNS['main_name'][0]}{row}", accounts[aid]["name"], bad)
                    ws[f"{MAIN_COLUMNS['main_id'][0]}{row}"] = f"K{aid}"

            def meta(i):
                acc = accounts.get(i["account_id"])
                if i.get("payment_group") and i["kind"] in ("card_sub", "autogiro", "bill"):
                    key = {"card_sub":"tab_subs", "autogiro":"tab_autogiro", "bill":"tab_fixed"}[i["kind"]]
                    return {key: i["payment_group"]}
                if i["kind"] in calc.INCOME_KINDS:
                    return {"pay_day": i["pay_day"], "income_kind": calc.KIND_LABEL[i["kind"]]}
                if i["kind"] == "debt_payment" and i["debt_id"]:
                    return {"pay_debt": f"L{i['debt_id']}"}
                if i["kind"] == "savings_transfer" and acc:
                    return {"sav_name": acc["name"], "sav_kind": "isk" if acc["purpose"] == "isk" else acc["kind"], "sav_id": f"K{acc['id']}"}
                return {}

            def ent(kinds):
                return [{"kind":i["kind"], "method":i["method"], "amort":i["amort"], "interest":i["interest"],
                         "debt": debt_names.get(i["debt_id"], ""), "meta": meta(i), "payment_group":i.get("payment_group"),
                         "label": _label(i), "amount": calc.eff(i), "marker": i["marker"] or "",
                         "recurring": i["recurring"], "note": i["note"] or "",
                         "debit": debit_text(i) if calc.direct_debit(i) else None,
                         "info": i["note"] or (f"{i['pay_day']}:e" if i["pay_day"] else "")}
                        for i in items if i["kind"] in kinds]
            parts = []

            def fill(title, *args, **kw):
                mine = []
                _fill(ws, *args, bad=bad, parts=mine, **kw)
                if mine:
                    notes.append(_merged_note(m, title, mine))
                    parts.extend(mine)
            fill("inkomster", INCOME_ROWS, "B", "C", ent(calc.INCOME_KINDS), info_col="D", group="inkomst", rec="rec_income")
            fill("fasta räkningar", FIXED_ROWS, "G", "H", ent(("bill", "debt_payment")), marker_col="F", method_col="AA",
                 group="fast", rec="rec_fixed", debit="debit_fixed")
            fill("abonnemang", SUB_ROWS, "K", "L", ent(("card_sub",)), marker_col="J", method_col="AB",
                 group="abonnemang", rec="rec_subs", debit="debit_subs")
            fill("autogiro", AG_ROWS, "N", "O", ent(("autogiro", "savings_transfer")), method_col="AC",
                 group="autogiro", rec="rec_autogiro", debit="debit_autogiro")
            main_pay = {14: [], 15: []}
            repeats = {14: [], 15: [], 22: [], 23: []}  # H14, H15, C22 och C23 kan vara summor
            extra = []
            for i in items:
                acc = accounts.get(i["account_id"]) or {}
                if i["kind"] == "reserve_payment" and acc and acc["id"] == primary["tax"] and _in_main_cells(i):
                    row = 15 if calc.payment_class(i) == "lenses" else 14
                    main_pay[row].append({"kind": i["kind"], "label": _label(i), "amount": calc.eff(i), "method": i["method"],
                                          "recurring": i["recurring"], "marker": i["marker"], "note": i["note"],
                                          "debit": debit_text(i) if calc.direct_debit(i) else None})
                    repeats[row].append(i["recurring"])
                elif i["kind"] in ("reserve_payment","card_invoice"):
                    extra.append((i,acc))
            ws["G15"] = LENSES
            for row, paid in main_pay.items():
                if differs := _reserve_cell(ws, row, paid, parts):
                    notes.append(f"Blad {m}, H{row}: {len(paid)} betalningar ur reserv har olika {differs}. Varje betalning finns "
                                 f"i kolumn {META['part_of']}–{META['part_note']} och {META['part_debit']}.")
            if extra:
                for col,label in zip("WXYZ",("Övrig betalning","Belopp","Typ","Reservkonto")):
                    ws[col+"1"] = label
                for row,(i,acc) in enumerate(extra,2):
                    _text(ws, f"W{row}", _label(i), bad)
                    ws[f"X{row}"] = kr(calc.eff(i))
                    ws[f"{META['rec_extra']}{row}"] = _recurring([i["recurring"]])
                    ws[f"{META['method_extra']}{row}"] = i["method"] or None
                    if calc.direct_debit(i):
                        ws[f"{META['debit_extra']}{row}"] = debit_text(i)
                    if i["kind"]=="card_invoice":
                        ws[f"Y{row}"] = "Kreditkortsfaktura"
                    else:
                        purpose = acc.get("purpose")
                        if purpose == "tax" and not _in_main_cells(i):
                            ws[f"Y{row}"] = RESERVE_TYPES["tax"]
                        elif purpose == "tax":
                            ws[f"Y{row}"] = "Linser" if calc.payment_class(i) == "lenses" else "Fordonsskatt"
                        else:
                            _text(ws, f"Y{row}", _reserve_type(purpose), bad)
                        if acc:
                            _text(ws, f"Z{row}", acc["name"], bad)
                            ws[f"{META['pay_account']}{row}"] = f"K{acc['id']}"
            tr = None  # tom C22 är inte samma sak som en vald nolla
            tax = 0
            other = []
            for i in items:
                if i["kind"] == "reserve_alloc":
                    acc = accounts.get(i["account_id"])
                    if acc and acc["id"] == primary["tax"]:
                        tax += calc.eff(i)
                        repeats[23].append(i["recurring"])
                    elif acc and acc["id"] == primary["transport"]:
                        tr = (tr or 0) + calc.eff(i)
                        repeats[22].append(i["recurring"])
                    else:
                        other.append((i, acc))
            if other:
                for row, (i, acc) in enumerate(other, 2):
                    _text(ws, f"{META['alloc_label']}{row}", i["label"], bad)
                    ws[f"{META['alloc_amount']}{row}"] = kr(calc.eff(i))
                    ws[f"{META['rec_alloc']}{row}"] = _recurring([i["recurring"]])
                    if acc:
                        _text(ws, f"{META['alloc_type']}{row}", _reserve_type(acc["purpose"]), bad)
                        _text(ws, f"{META['alloc_name']}{row}", acc["name"], bad)
                        ws[f"{META['alloc_id']}{row}"] = f"K{acc['id']}"
                col = META["alloc_amount"]
                ws["B25"], ws["C25"] = "Övriga reserver", f"=SUM({col}2:{col}{max(60, len(other) + 1)})"
            ws["C22"], ws["C23"] = kr(tr), kr(tax)
            for row, values in repeats.items():
                ws[f"{META['rec_fixed' if row < 20 else 'rec_income']}{row}"] = _recurring(values)
            drow = []
            for d in debts:
                row = next((r for r in ledgers[d["id"]]["rows"] if (r["year"], r["month"]) == (year, m)), None)
                if row and row["closing"] is not None:
                    drow.append({"label": d["name"], "amount": row["closing"], "meta": {"bal_debt": f"L{d['id']}"}})
            fill("skuldsaldon", DEBT_ROWS, "N", "O", drow, group="skuld")
            _write_parts(ws, parts, bad)
            if mo["note"]:
                _text(ws, "B35", "Anteckning: " + mo["note"], bad)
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
    sp["B1"], sp["C1"], sp["D1"] = "Konto", "Typ", "Saldo enligt plan"
    sp["E1"] = "Bokfört saldo"
    sp["F1"] = "Värdedatum för ISK"
    r = 2
    for a in accounts.values():
        if (a["kind"] == "bank" or not calc.visible_in_year(conn, a, year) or _future_account(conn, a, year)
                or calc.simple_transport(conn, a, (year, 12))):
            continue
        led = calc.account_ledger(conn, a["id"], (year, 12))
        _text(sp, f"B{r}", a["name"], bad)
        kinds = {"savings": "Sparkonto", "child_savings": "Barnsparande", "reserve": "Reserv"}
        investment = a["purpose"] == "isk"
        sp.cell(row=r, column=3, value="ISK / fonder" if investment else kinds.get(a["kind"], a["kind"]))
        if investment and led["actual_as_of"]:
            sp.cell(row=r, column=6, value=led["actual_as_of"])
        sp.cell(row=r, column=5, value=kr(led["actual_balance"]) if led["actual_balance"] is not None else "okänt")
        sp.cell(row=r, column=4, value=kr(led["balance"]) if led["balance"] is not None else "okänt")
        r += 1

    notes += _supplementary(wb, supp, bad)
    changes = wb["ÄNDRA!!"]
    if changes["A1"].value is None and changes["A2"].value is None:
        changes["A1"] = f"{EXPORT_HEAD}{year}. Månadsbladen 1–12 följer referensstrukturen."
        changes["A2"] = RESERVE_HELP
    if "ÅRS Ekonomi" in supp:
        ys["J1"] = "Ursprungligt underlag finns i appen (Import → Underlag)."
    warnings = []
    if bad:
        cells = ", ".join(bad[:10]) + (f" och {len(bad) - 10} till" if len(bad) > 10 else "")
        warnings.append(f"{CLEANED}: {cells}. Beloppen påverkas inte. Rätta namnen i appen.")
    for text in warnings + [NOTE + n for n in notes]:
        changes.cell(row=changes.max_row + 1, column=1, value=text).data_type = "s"
    return save_with_cache(wb), warnings, notes
