"""Skapar en helt fiktiv testfil i referensstrukturen (19 blad).

Innehåller medvetet: H14 fordonsskatt (månad 3) som äldre kalkyl dubbelräknar, symboler i F/J,
belopp utanför summor (månad 5), formel utan sparat resultat (månad 7), tomt värde och nolla (månad 8),
prisändring på abonnemang (från månad 9), sparande i autogiro och en årsformel som bara refererar en månad.

Körs:  python -m tools.make_test_xlsx testdata/fiktiv-ekonomi.xlsx
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import openpyxl  # noqa: E402

from app.xlsx_util import save_with_cache  # noqa: E402

SHEETS = ["ÄNDRA!!"] + [str(i) for i in range(1, 13)] + ["Blad2", "ÅRS Ekonomi", "Spar1", "Underhållstöd",
                                                       "Unerhåll uträkning avdrag", "Blad1"]

INCOMES = [("Lön (netto)", 30000, "25:e"), ("Barnbidrag", 1250, "20:e"), ("Bostadsbidrag", 750, "18:e")]
FIXED = [("Hyra", 8200, "✓"), ("El", 700, ""), ("Hemförsäkring", 300, "*"), ("Bredband", 400, ""),
         ("Bilförsäkring", 600, ""), ("Billån", 1000, "✓"), ("Fack och a-kassa", 450, ""), ("Tandvård", 350, "")]
SUBS = [("Streaming", 129, "!"), ("Musiktjänst", 119, ""), ("Molnlagring", 29, ""), ("Dagstidning", 199, ""),
        ("Gym", 124, "")]
AUTOGIRO = [("Sparkonto buffert", 1000), ("Barnsparande", 500), ("Fondspar", 500), ("Hemlarm", 400)]


def build():
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for s in SHEETS:
        wb.create_sheet(s)
    for m in range(1, 13):
        ws = wb[str(m)]
        ws["B2"], ws["C2"] = "Bruttolön", 40000
        for i, (lab, amt, info) in enumerate(INCOMES):
            ws[f"B{4+i}"], ws[f"C{4+i}"], ws[f"D{4+i}"] = lab, amt, info
        ws["B15"], ws["C15"] = "Summa inkomster", "=SUM(C4:C14)"
        for i, (lab, amt, sym) in enumerate(FIXED):
            ws[f"G{2+i}"], ws[f"H{2+i}"] = lab, amt
            if sym:
                ws[f"F{2+i}"] = sym
        ws["G14"] = "Fordonsskatt"
        ws["H14"] = 1500 if m == 3 else None
        ws["G15"] = "Övrigt"
        ws["H33"], ws["G33"] = "=SUM(H2:H32)", "Summa fasta"  # äldre kalkyl tar med H14:H15
        for i, (lab, amt, sym) in enumerate(SUBS):
            if lab == "Streaming" and m >= 9:
                amt = 149
            ws[f"K{2+i}"], ws[f"L{2+i}"] = lab, amt
            if sym:
                ws[f"J{2+i}"] = sym
        ws["L31"], ws["K31"] = "=SUM(L2:L30)", "Summa abonnemang"
        ws["N2"], ws["O2"] = "Billån", 20000 - 800 * (m - 1)
        ws["N3"], ws["O3"] = "Studielån", 85000 - 600 * (m - 1)
        ws["N4"], ws["O4"] = "Internt lån (syster)", max(0, 3000 - 500 * (m - 1))
        for i, (lab, amt) in enumerate(AUTOGIRO):
            ws[f"N{20+i}"], ws[f"O{20+i}"] = lab, amt
        ws["O31"], ws["N31"] = "=SUM(O20:O30)", "Summa autogiro"
        ws["B18"], ws["C18"] = "Summa räkningar", "=H33+L31+O31"
        ws["B19"], ws["C19"] = "Kvar efter räkningar", "=C15-C18"
        ws["B20"], ws["C20"] = "Levnadsbudget", 10000
        ws["B21"], ws["C21"] = "Kvar efter reserver", "=C19-C22-C23"
        ws["B22"], ws["C22"] = "Transport", 2000
        ws["B23"], ws["C23"] = "Skattereserv (fordonsskatt)", 500
        ws["B24"], ws["C24"] = "Extra sparande", "=C21-C20"
        ws["B26"], ws["C26"] = "Delsumma fasta + abonnemang", "=H33+L31"
        ws["B27"], ws["C27"] = "Delsumma autogiro", "=O31"
        ws["B29"], ws["C29"] = "Totalsumma", "=H33+L31+O31"
        if m == 5:
            ws["H34"] = 350          # belopp utanför summorna
            ws["G34"] = "Glasögon"
            ws["I8"] = 99            # lösryckt belopp
        if m == 6:
            ws["H15"] = 250
            ws["G15"] = "Veterinär"
        if m == 8:
            ws["G10"] = "Hundförsäkring"   # ny kategori, tomt värde
            ws["G11"], ws["H11"] = "Parkering", 0
    ys = wb["ÅRS Ekonomi"]
    ys["B1"], ys["C1"], ys["D1"] = "Månad", "Nettoinkomster", "Räkningar"
    names = ["Januari", "Februari", "Mars", "April", "Maj", "Juni", "Juli", "Augusti", "September", "Oktober",
             "November", "December"]
    for m in range(1, 13):
        ys[f"B{m+1}"] = names[m - 1]
        ys[f"C{m+1}"] = f"='{m}'!C15"
        ys[f"D{m+1}"] = f"='{m}'!C18"
    ys["B14"], ys["C14"], ys["D14"] = "Året", "=SUM(C2:C13)", "='12'!C18*12"  # felaktig årsformel
    ys["B15"], ys["C15"] = "Årets skattereserv", "='3'!C23"
    a = wb["ÄNDRA!!"]
    a["A1"] = "Mall – ändra beloppen varje månad (fiktiva värden)"
    a["B3"], a["C3"] = "Ny hyra från april", 8400
    b2 = wb["Blad2"]
    b2["A1"], b2["B1"] = "Anteckningar", "Testdata"
    sp = wb["Spar1"]
    sp["B1"], sp["C1"] = "Konto", "Saldo"
    sp["B2"], sp["C2"] = "Sparkonto buffert", 15000
    sp["B3"], sp["C3"] = "Barnsparande", 8000
    u = wb["Underhållstöd"]
    u["B1"], u["C1"] = "Barn", "Belopp/mån"
    u["B2"], u["C2"] = "Barn A", 1500
    u["B3"], u["C3"] = "Barn B", 1500
    u["B4"], u["C4"] = "Summa", "=SUM(C2:C3)"
    ua = wb["Unerhåll uträkning avdrag"]
    ua["B1"], ua["C1"], ua["D1"] = "Dagar", "Avdrag/dag", "Avdrag"
    ua["B2"], ua["C2"], ua["D2"] = 6, 40, "=B2*C2"
    b1 = wb["Blad1"]
    b1["A1"] = "Tomt hjälpblad"
    # Månad 7: C15 får ingen sparad cache (formel utan resultat)
    return save_with_cache(wb, skip={("7", "C15")})


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "testdata/fiktiv-ekonomi.xlsx"
    from pathlib import Path
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, "wb") as f:
        f.write(build())
    print("Skrev", out)
