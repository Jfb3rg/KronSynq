"""Granskningens Excel-fynd 2, 11, 13, 14, 17 och 21. Alla namn och belopp är påhittade."""
import io
import unittest

import openpyxl

from app import calc, db, planning, xlsx_export, xlsx_import
from app.xlsx_util import META_COLUMNS, clean_text, save_with_cache
from tests.helpers import ServerMixin, TempDataMixin, kr

STOP = xlsx_import.STOP
COL = {key: col for key, (col, _) in META_COLUMNS.items()}
TABLES = ("months", "items", "debts", "debt_balances", "accounts", "reserve_checks")


class Base(TempDataMixin, unittest.TestCase):
    def account(self, name, kind="reserve", purpose="other", **kw):
        row = dict(name=name, kind=kind, purpose=purpose if kind == "reserve" else "", **kw)
        return self.conn.execute(f"INSERT INTO accounts({','.join(row)}) VALUES({','.join('?' * len(row))})",
                                 list(row.values())).lastrowid

    def debt(self, name, balance=None, year=2025, month=1, **kw):
        row = dict(name=name, **kw)
        did = self.conn.execute(f"INSERT INTO debts({','.join(row)}) VALUES({','.join('?' * len(row))})",
                                list(row.values())).lastrowid
        if balance is not None:
            self.conn.execute("INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(?,?,?,?)",
                              (did, year, month, balance))
        return did

    def add(self, kind, label, amount, year=2025, month=1, **kw):
        mid = db.get_or_create_month(self.conn, year, month)[0]
        row = dict(month_id=mid, kind=kind, label=label, budget=amount, **kw)
        return self.conn.execute(f"INSERT INTO items({','.join(row)}) VALUES({','.join('?' * len(row))})",
                                 list(row.values())).lastrowid

    def loans(self, *rows, sheets=("1",), **cells):
        """Vanlig arbetsbok med lånerader från N2 och valfria celler på första bladet."""
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        for name in sheets:
            ws = wb.create_sheet(name)
            ws["B4"], ws["C4"] = "Lön", 30000
            for r, (label, amount) in enumerate(rows, 2):
                ws[f"N{r}"], ws[f"O{r}"] = label, amount
        for cell, value in cells.items():
            wb[sheets[0]][cell] = value
        return wb

    def preview(self, wb, year=2025):
        data = wb if isinstance(wb, bytes) else save_with_cache(wb)
        return xlsx_import.analyze(data, year, None, "fiktiv.xlsx", self.conn)

    def export(self, year=2025, edit=None):
        data = xlsx_export.build(self.conn, year)
        if edit:
            wb = openpyxl.load_workbook(io.BytesIO(data))
            edit(wb)
            data = save_with_cache(wb)
        return data

    def commit(self, p, choices=None, strategy=None):
        strategies = {str(m["month"]): strategy for m in p["months"]} if strategy else None
        with db.tx(self.conn):
            return xlsx_import.commit(self.conn, p, choices, strategies)

    def undo(self, batch):
        with db.tx(self.conn):
            xlsx_import.undo(self.conn, batch)

    def stopped(self, p, text, choices=None, strategy=None):
        before = list(self.conn.iterdump())
        with self.assertRaisesRegex(xlsx_import.ImportFailure, text):
            self.commit(p, choices, strategy)
        self.assertEqual(before, list(self.conn.iterdump()))

    def flags(self, p, *types):
        return [f for f in p["flags"] if f["type"] in types]

    def items(self, year=2025, month=1, kind=None):
        return [i for i in calc.load_month(self.conn, year, month)[1] if kind in (None, i["kind"])]

    def balances(self, year=2025):
        return {(r[0], r[1]): r[2] for r in self.conn.execute(
            "SELECT d.name, b.month, b.balance FROM debt_balances b JOIN debts d ON d.id=b.debt_id WHERE year=?", (year,))}

    def state(self):
        """Allt ekonomiskt underlag. Importhistoriken får skilja efter Ångra."""
        return {t: [tuple(r) for r in self.conn.execute(f"SELECT * FROM {t} ORDER BY 1,2,3")] for t in TABLES}

    @staticmethod
    def option(flag, text):
        return next(o["value"] for o in flag["options"] if text in o["label"])


class LoanTest(Base):
    def two(self, **kw):
        return self.loans(("Banklån", 100000), ("banklån ", 50000), **kw)

    def test_2_samma_namn_maste_sarskiljas(self):
        before = self.state()
        p = self.preview(self.two(sheets=("1", "2")))
        first, second = self.flags(p, "loan_link")
        self.assertEqual((first["ref"], second["ref"], first["default"]), ("O2", "O3", STOP))
        self.stopped(p, "Banklån")
        self.stopped(p, "samma lån", {f["id"]: self.option(f, "(1)") for f in (first, second)})
        batch, summary = self.commit(p, {first["id"]: self.option(first, "(1)"), second["id"]: self.option(second, "(2)")})
        self.assertEqual(summary["debt_balances"], 4)
        self.assertEqual(self.balances(), {("Banklån (1)", 1): kr(100000), ("Banklån (1)", 2): kr(100000),
                                           ("Banklån (2)", 1): kr(50000), ("Banklån (2)", 2): kr(50000)})
        self.assertEqual(sum(d["balance"] for d in calc.year_summary(self.conn, 2025)["balances"]["debts"]), kr(150000))
        self.undo(batch)
        self.assertEqual(self.state(), before)

    def test_2_angra_efter_sammanfogning_och_ersattning(self):
        a, b = self.debt("Banklån", kr(90000)), self.debt("Billån", kr(40000))
        self.add("debt_payment", "Banklån", kr(900), debt_id=a, amort=kr(700), interest=kr(200))
        before = self.state()
        for strategy, expected in (("merge", kr(90000)), ("replace", kr(100000))):
            p = self.preview(self.two())
            one, two = self.flags(p, "loan_link")
            choices = {one["id"]: f"debt:{a}", two["id"]: self.option(two, "(2)")}
            choices.update({f["id"]: "accept" for f in self.flags(p, "replace_links")})
            batch, _ = self.commit(p, choices, strategy)
            self.assertEqual(self.balances(), {("Banklån", 1): expected, ("Banklån (2)", 1): kr(50000),
                                               ("Billån", 1): kr(40000)})
            self.undo(batch)
            self.assertEqual(self.state(), before, strategy)
        self.assertEqual(self.balances()["Billån", 1], kr(40000), b)

    def test_2_saldo_kan_hoppas_over_och_redovisas(self):
        p = self.preview(self.two())
        one, two = self.flags(p, "loan_link")
        summary = self.commit(p, {one["id"]: self.option(one, "(1)"), two["id"]: "none"})[1]
        self.assertEqual(list(self.balances().values()), [kr(100000)])
        self.assertEqual([x["ref"] for x in summary["skipped_items"]], ["O3"])

    def test_2_aldre_import_med_dubblett_lamnar_inget_saldo_efter_angra(self):
        import json
        batch, _ = self.commit(self.preview(self.loans(("Banklån", 50000))))
        snap = json.loads(self.conn.execute("SELECT snapshot FROM import_batches").fetchone()[0])
        row = dict(self.conn.execute("SELECT * FROM debt_balances").fetchone())
        snap["debt_balances"].append({**row, "id": 99, "balance": kr(100000)})
        self.conn.execute("UPDATE import_batches SET snapshot=?", (json.dumps(snap),))
        self.undo(batch)
        self.assertEqual((self.balances(), self.state()["debts"]), ({}, []))

    def test_2_lika_namn_i_appen_foljer_nummer_i_egen_export(self):
        a, b = self.debt("Banklån", kr(100000)), self.debt("Banklån", kr(50000))
        self.add("debt_payment", "Betalning", kr(500), debt_id=b, amort=kr(400), interest=kr(100))
        data = self.export()
        p = self.preview(data, 2030)
        self.assertFalse(self.flags(p, "loan_link"))
        self.commit(p)
        self.assertEqual([tuple(r) for r in self.conn.execute(
            "SELECT debt_id,balance FROM debt_balances WHERE year=2030 ORDER BY debt_id")], [(a, kr(100000)), (b, kr(50000))])
        self.assertEqual(self.items(2030)[0]["debt_id"], b)
        # utan nummer går det inte att avgöra vilket lån som avses
        def strip(wb):
            wb["1"].delete_cols(openpyxl.utils.column_index_from_string(COL["pay_day"]), 20)
        p = self.preview(self.export(edit=strip), 2031)
        self.assertEqual({f["default"] for f in self.flags(p, "loan_link")}, {STOP})
        self.stopped(p, "Banklån")

    def test_2_egen_export_till_tom_databas_haller_isar_lanen(self):
        self.debt("Banklån", kr(100000)), self.debt("Banklån", kr(50000))
        self.add("bill", "Hyra", kr(5000))
        data = self.export()
        for table in ("items", "debt_balances", "debts", "months"):
            self.conn.execute(f"DELETE FROM {table}")
        self.commit(self.preview(data))
        self.assertEqual(self.balances(), {("Banklån", 1): kr(100000), ("Banklån (2)", 1): kr(50000)})

    def test_11_arkiverat_lan_kraver_val(self):
        old = self.debt("Banklån", archived=1)
        before = self.state()
        p = self.preview(self.loans(("Banklån", 100000)))
        flag, = self.flags(p, "loan_link")
        self.assertIn("arkiverat", flag["text"])
        self.stopped(p, "arkiverat")
        batch, _ = self.commit(p, {flag["id"]: self.option(flag, "Skapa nytt")})
        self.assertEqual([(d["id"] != old, d["balance"]) for d in calc.year_summary(self.conn, 2025)["balances"]["debts"]
                          if d["balance"]], [(True, kr(100000))])
        self.undo(batch)
        self.assertEqual(self.state(), before)
        self.assertNotIn(f"debt:{old}", [o["value"] for o in flag["options"]])
        self.stopped(p, "ändrats|ogiltig|Ogiltig", {flag["id"]: f"debt:{old}"})
        self.conn.execute("UPDATE debts SET archived=0 WHERE id=?", (old,))
        self.commit(self.preview(self.loans(("Banklån", 100000))))
        self.assertEqual(self.conn.execute("SELECT debt_id FROM debt_balances").fetchone()[0], old)

    def test_11_aktivt_lan_gar_fore_arkiverat_med_samma_namn(self):
        self.debt("Banklån", archived=1)
        new = self.debt("Banklån")
        p = self.preview(self.loans(("Banklån", 100000)))
        self.assertFalse(self.flags(p, "loan_link"))
        self.commit(p)
        self.assertEqual(self.conn.execute("SELECT debt_id FROM debt_balances").fetchone()[0], new)

    def test_11_aldre_ars_export_behaller_arkiverat_lan(self):
        old = self.debt("Billån", kr(20000), archived=1)
        self.debt("Banklån", kr(70000))
        self.add("debt_payment", "Billån", kr(500), debt_id=old, amort=kr(400), interest=kr(100))
        data = self.export()
        ws = openpyxl.load_workbook(io.BytesIO(data))["1"]
        self.assertEqual({ws[f"N{r}"].value: ws[f"O{r}"].value for r in (2, 3)}, {"Banklån": 70000, "Billån": 20000})
        self.assertEqual(ws["U2"].value, "Billån")
        p = self.preview(data, 2030)
        flag, = self.flags(p, "loan_link")
        self.assertNotIn(f"debt:{old}", [o["value"] for o in flag["options"]])
        self.conn.execute("INSERT INTO meta VALUES(?, '2031')", (f"archived-debts-{old}",))
        self.commit(self.preview(data, 2030))
        self.assertEqual(self.items(2030)[0]["debt_id"], old)

    def test_lan_som_arkiveras_efter_forhandsgranskning_stoppar(self):
        did = self.debt("Banklån")
        p = self.preview(self.loans(("Banklån", 100000)))
        self.conn.execute("UPDATE debts SET archived=1 WHERE id=?", (did,))
        self.stopped(p, "Läs in filen igen")

    def test_fler_lan_an_rader_blir_inte_ett_pahittat_lan(self):
        for n in range(16):
            self.debt(f"Lån {n}", kr(100 + n))
        self.add("bill", "Hyra", kr(5000))
        def older(wb):  # exporter före 0.4.1 saknar delposter
            wb["1"].delete_cols(openpyxl.utils.column_index_from_string(COL["merged"]), 20)
        for year, edit, balances in ((2030, older, 13), (2031, None, 16)):
            p = self.preview(self.export(edit=edit), year)
            self.assertEqual(len(p["months"][0]["debts"]), balances)
            self.assertEqual(any("flera lån" in f["text"] for f in self.flags(p, "debt_incomplete")), edit is older)
            self.commit(p)
            self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM debts").fetchone()[0], 16)
            self.assertEqual(len(self.balances(year)), balances)


class AccountTest(Base):
    def setUp(self):
        super().setUp()
        self.trip, self.home = self.account("Resa"), self.account("Hem")
        self.fund = self.account("Fond", "savings")
        self.kid = self.account("Barnspar", "child_savings")

    def fill(self):
        self.add("net_salary", "Lön", kr(30000))
        self.add("reserve_alloc", "Resa", kr(400), account_id=self.trip)
        self.add("reserve_alloc", "Hem", kr(600), account_id=self.home)
        self.add("reserve_payment", "Målarfärg", kr(150), account_id=self.home)
        self.add("savings_transfer", "Månadsspar", kr(700), account_id=self.fund, method="autogiro")
        self.add("savings_transfer", "Månadsspar", kr(300), account_id=self.kid, method="autogiro")

    def links(self, year=2025):
        return sorted((i["kind"], i["label"], i["budget"], i["account_id"]) for i in self.items(year))

    def test_13_tydlig_typ_gar_fore_namn(self):
        self.add("autogiro", "Barnförsäkring", kr(300))
        self.add("savings_transfer", "Utan ledtråd", kr(200))
        p = self.preview(self.export(), 2030)
        self.assertFalse(self.flags(p, "autogiro_savings"))
        self.commit(p)
        self.assertEqual({i["label"]: i["kind"] for i in self.items(2030)},
                         {"Barnförsäkring": "autogiro", "Utan ledtråd": "savings_transfer"})

    def test_13_aldre_export_och_ny_rad(self):
        self.add("autogiro", "Barnförsäkring", kr(300))

        def older(wb):
            wb["1"]["Q20"] = None
            wb["1"].delete_cols(openpyxl.utils.column_index_from_string(COL["pay_day"]), 20)
        flag, = self.flags(self.preview(self.export(edit=older), 2030), "autogiro_savings")
        self.assertEqual(flag["default"], "autogiro")

        def new_row(wb):
            wb["1"]["N21"], wb["1"]["O21"] = "Fondspar", 100
        flag, = self.flags(self.preview(self.export(edit=new_row), 2030), "autogiro_savings")
        self.assertEqual((flag["ref"], flag["default"]), ("O21", "savings_transfer"))

    def test_14_konton_bevaras_vid_ersatt_och_nytt_ar(self):
        self.fill()
        before, summary = self.links(), calc.month_summary(self.conn, 2025, 1)[2]
        state = self.state()
        data = self.export()
        self.assertEqual(len(openpyxl.load_workbook(io.BytesIO(data)).sheetnames), 19)
        self.assertEqual(openpyxl.load_workbook(io.BytesIO(data), data_only=True)["1"]["C25"].value, 1000)
        p = self.preview(data)
        self.assertFalse(self.flags(p, "account_link", "replace_links", "outside_sum", "formula_no_cache", "reserve_sum"))
        batch, _ = self.commit(p, strategy="replace")
        self.assertEqual(self.links(), before)
        self.undo(batch)
        self.assertEqual(self.state(), state)
        self.commit(self.preview(data, 2030))
        self.assertEqual(self.links(2030), before)
        after = calc.month_summary(self.conn, 2030, 1)[2]
        for key in ("allocs", "disposable", "savings_part", "reserve_payments", "cashflow"):
            self.assertEqual(after[key], summary[key], key)

    def test_14_lika_namn_pa_olika_konton_kopieras_var_for_sig(self):
        self.fill()
        self.commit(self.preview(self.export(), 2030))
        rows = planning.preview(self.conn, (2030, 1), (2030, 2))["rows"]
        self.assertEqual(sorted(r["account_id"] for r in rows if r["kind"] == "savings_transfer"), [self.fund, self.kid])

    def test_14_sammanfoga_dubblerar_inte(self):
        self.fill()
        before = self.links()
        p = self.preview(self.export())
        self.assertEqual({r["status"] for r in p["merge_plan"][0]["rows"] if r["ref"].startswith("AK")}, {"same"})
        self.conn.execute("DELETE FROM items WHERE label='Hem'")
        p = self.preview(self.export())
        self.commit(p, strategy="merge")
        self.assertEqual(self.links(), [x for x in before if x[1] != "Hem"])

    def test_14_ny_avsattning_i_filen_kraver_val_vid_sammanfogning(self):
        self.fill()
        data = self.export()
        self.conn.execute("DELETE FROM items WHERE label='Hem'")
        p = self.preview(data)
        flag, = [f for f in self.flags(p, "merge_conflict") if f["ref"].startswith("AK")]
        self.stopped(p, "avsättningar", strategy="merge")
        self.commit(p, {f["id"]: "add" if f is flag else "skip" for f in self.flags(p, "merge_conflict")}, "merge")
        self.assertIn(("reserve_alloc", "Hem", kr(600), self.home), self.links())

    def test_ersatt_varnar_for_dragningsdatum(self):
        self.add("autogiro", "Larm", kr(65), due_date="2025-01-19")
        before = self.state()
        p = self.preview(self.loans())
        flag, = self.flags(p, "replace_links")
        self.assertIn("dragningsdatum 2025-01-19", flag["text"])
        self.stopped(p, "Ersätt", strategy="replace")
        batch, _ = self.commit(p, {flag["id"]: "accept"}, "replace")
        self.undo(batch)
        self.assertEqual(self.state(), before)

    def test_14_ersatt_visar_forlorade_kopplingar(self):
        self.fill()
        before = self.state()
        wb = self.loans()
        p = self.preview(wb)
        flag, = self.flags(p, "replace_links")
        for name in ("Resa", "Hem", "Fond", "Barnspar"):
            self.assertIn(name, flag["text"])
        self.assertEqual(flag["data"]["month"], 1)
        self.commit(p)  # Hoppa över är förval och berörs inte
        self.assertEqual(self.state(), before)
        self.stopped(p, "Ersätt", strategy="replace")
        batch, _ = self.commit(p, {flag["id"]: "accept"}, "replace")
        self.undo(batch)
        self.assertEqual(self.state(), before)

    def test_14_en_enda_summa_valjer_aldrig_forsta_kontot(self):
        self.fill()

        def older(wb):
            wb["1"]["C25"] = 1000
            wb["1"].delete_cols(openpyxl.utils.column_index_from_string(COL["pay_day"]), 20)
        data = self.export(edit=older)
        p = self.preview(data, 2030)
        flag = next(f for f in self.flags(p, "account_link") if f["ref"] == "C25")
        self.assertEqual(flag["default"], STOP)
        self.stopped(p, "övriga reserver")
        self.commit(p, {flag["id"]: f"account:{self.home}"})
        self.assertEqual([(i["budget"], i["account_id"]) for i in self.items(2030, kind="reserve_alloc")],
                         [(kr(1000), self.home)])

    def test_14_arkiverat_eller_dubblerat_konto_kraver_val(self):
        self.fill()
        data = self.export()
        self.conn.execute("UPDATE accounts SET archived=1 WHERE id=?", (self.home,))
        twin = self.account("Hem")
        p = self.preview(data, 2030)
        flags = self.flags(p, "account_link")
        self.assertEqual({f["default"] for f in flags}, {STOP})
        self.stopped(p, "arkiverat")
        self.commit(p, {f["id"]: f"account:{twin}" for f in flags})
        self.assertEqual({i["account_id"] for i in self.items(2030) if i["label"] in ("Hem", "Målarfärg")}, {twin})

    def test_14_omdopt_konto_valjs_inte_tyst(self):
        self.fill()
        data = self.export()
        self.conn.execute("UPDATE accounts SET name='Renovering' WHERE id=?", (self.home,))
        flags = self.flags(self.preview(data, 2030), "account_link")
        self.assertTrue(flags and all("Renovering" in f["text"] and f["default"] == STOP for f in flags))
        self.account("Hem")
        flags = self.flags(self.preview(data, 2030), "account_link")
        self.assertTrue(flags and all("Renovering" in f["text"] for f in flags))

    def test_14_nya_konton_skapas_en_gang_och_tas_bort_vid_angra(self):
        self.fill()
        data = self.export()
        for table in ("items", "months"):
            self.conn.execute(f"DELETE FROM {table}")
        self.conn.execute("DELETE FROM accounts WHERE id IN (?,?,?,?)", (self.trip, self.home, self.fund, self.kid))
        before = self.state()
        batch, _ = self.commit(self.preview(data))
        self.assertEqual({(r["name"], r["kind"]) for r in self.conn.execute("SELECT * FROM accounts WHERE id>3")},
                         {("Resa", "reserve"), ("Hem", "reserve"), ("Fond", "savings"), ("Barnspar", "child_savings")})
        self.undo(batch)
        self.assertEqual(self.state(), before)

    def test_14_samma_namn_pa_nytt_sparkonto_och_ny_reserv(self):
        saving = self.account("Resa", "savings")
        extra = self.account("Andra skatten", purpose="tax")
        self.add("reserve_alloc", "Resa", kr(400), account_id=self.trip)
        self.add("savings_transfer", "Resa", kr(500), account_id=saving)
        self.add("reserve_alloc", "Andra skatten", kr(600), account_id=extra)
        data = self.export()
        self.conn.execute("DELETE FROM months")
        self.conn.execute("DELETE FROM accounts WHERE id IN (?,?,?)", (self.trip, saving, extra))
        before = self.state()
        batch, _ = self.commit(self.preview(data))
        rows = self.conn.execute("SELECT a.name,a.kind,a.purpose,i.budget FROM accounts a "
                                 "JOIN items i ON i.account_id=a.id ORDER BY i.budget")
        self.assertEqual([tuple(r) for r in rows], [
            ("Resa", "reserve", "other", kr(400)), ("Resa", "savings", "", kr(500)),
            ("Andra skatten", "reserve", "tax", kr(600))])
        self.undo(batch)
        self.assertEqual(self.state(), before)

    def test_reserv_kraver_giltigt_konto(self):
        self.fill()
        data = self.export()
        self.conn.execute("UPDATE accounts SET archived=1 WHERE id=?", (self.home,))
        p = self.preview(data, 2030)
        flag = next(f for f in self.flags(p, "account_link") if "Hem" in f["text"])
        self.assertNotIn("none", [o["value"] for o in flag["options"]])
        self.stopped(p, "ändrats", {flag["id"]: "none"})
        self.commit(p, {flag["id"]: "new:Hem"})
        self.assertTrue(all(i["account_id"] for i in self.items(2030) if i["kind"].startswith("reserve_")))

    def test_sparoverforing_till_befintligt_bankkonto(self):
        aid = self.conn.execute("SELECT id FROM accounts WHERE kind='bank'").fetchone()[0]
        self.add("savings_transfer", "Överföring", kr(500), account_id=aid)
        p = self.preview(self.export(), 2030)
        self.assertFalse(self.flags(p, "account_link"))
        self.commit(p)
        self.assertEqual(self.items(2030, kind="savings_transfer")[0]["account_id"], aid)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM accounts WHERE kind='bank'").fetchone()[0], 1)

    def test_okant_skuld_saldo_efter_ersatt(self):
        did = self.debt("Prov", opening=kr(20000))
        self.add("debt_payment", "Prov", kr(1000), debt_id=did, amort=kr(800), interest=kr(200), actual=kr(5000))
        self.assertIsNone(calc.debt_ledger(self.conn, did)["balance"])
        self.commit(self.preview(self.export()), strategy="replace")
        ledger = calc.debt_ledger(self.conn, did)
        self.assertTrue(ledger["rows"][0]["split_mismatch"])
        self.assertIsNone(ledger["balance"])

    def test_14_andrade_belopp_i_filen(self):
        self.fill()

        def row(wb):
            wb["1"][f"{COL['alloc_amount']}2"] = 450
        p = self.preview(self.export(edit=row), 2030)
        self.assertFalse(self.flags(p, "reserve_sum"))
        self.commit(p)
        self.assertEqual([i["budget"] for i in self.items(2030, kind="reserve_alloc")], [kr(450), kr(600)])

        def total(wb):
            wb["1"]["C25"] = 1200
        self.stopped(self.preview(self.export(edit=total), 2031), "C25")

    def test_14_flera_skattereserver_slas_inte_ihop(self):
        first, second = db.reserve_id(self.conn, "tax"), self.account("Skatt två", purpose="tax")
        for account, amount in ((first, 500), (second, 200)):
            self.add("reserve_alloc", f"Skatt {account}", kr(amount), account_id=account)
            self.add("reserve_payment", f"Linser {account}", kr(amount), account_id=account, payment_class="lenses")
        before = calc.month_summary(self.conn, 2025, 1)[2]
        self.commit(self.preview(self.export(), 2030))
        got = {(i["kind"], i["account_id"]): i["budget"] for i in self.items(2030)}
        self.assertEqual(got, {(k, a): kr(n) for k in ("reserve_alloc", "reserve_payment")
                               for a, n in ((first, 500), (second, 200))})
        after = calc.month_summary(self.conn, 2030, 1)[2]
        self.assertEqual((after["allocs"], after["disposable"]), (before["allocs"], before["disposable"]))

    def test_14_flyttade_rader_behaller_konton(self):
        self.fill()

        def shift(wb):
            from tests.test_import_fixes import shift
            shift(wb["1"], 1)
        self.commit(self.preview(self.export(edit=shift), 2030))
        self.assertEqual(self.links(2030), self.links())


class PayDayTest(Base):
    def test_17_dag_och_anteckning_ar_skilda(self):
        self.add("net_salary", "Lön", kr(30000), pay_day=25, note="Höjning 12 procent")
        self.add("benefit", "Bidrag", kr(1000), pay_day=20)
        self.add("other_income", "Extra", kr(500), note="Nivå 7")
        p = self.preview(self.export(), 2030)
        self.assertFalse(self.flags(p, "pay_day", "outside_sum"))
        self.commit(p)
        self.assertEqual({i["label"]: (i["pay_day"], i["note"]) for i in self.items(2030)},
                         {"Lön": (25, "Höjning 12 procent"), "Bidrag": (20, ""), "Extra": (None, "Nivå 7")})

    def test_17_bara_tydliga_dagar_tolkas(self):
        for text, day in (("25", 25), ("25:e", 25), ("den 25:e", 25), ("Utbetalas den 25", 25), ("25/1", 25),
                          ("2025-01-25", 25), ("25:e, höjning 12 procent", 25), ("25:e varje månad", 25), ("1:a", 1),
                          ("Höjning 12 procent", None), ("12 procent", None), ("Från 1:a mars", None), ("32", None),
                          ("0", None), ("20:e, 25:e", None), ("", None), (None, None)):
            self.assertEqual(xlsx_import.pay_day_of(text), day, text)

    def test_17_andrad_dag_i_filen_kraver_uppmarksamhet(self):
        self.add("net_salary", "Lön", kr(30000), pay_day=25)

        def edit(wb):
            wb["1"]["D4"] = "27:e"
        p = self.preview(self.export(edit=edit), 2030)
        flag, = self.flags(p, "pay_day")
        self.commit(p, {flag["id"]: "27"})
        self.assertEqual(self.items(2030)[0]["pay_day"], 27)


class CharacterTest(ServerMixin, Base):
    def test_21_styrtecken_stoppar_inte_exporten(self):
        bad = "\x07"
        account, saving = self.account(f"Re{bad}sa"), self.account(f"Fo{bad}nd", "savings")
        did = self.debt(f"Bank{bad}lån", kr(5000))
        self.add("net_salary", f"Lö{bad}n", kr(30000), note=f"No{bad}t")
        self.add("bill", f"=Hy{bad}ra", kr(5000), marker=f"!{bad}")
        self.add("debt_payment", "Lån", kr(100), debt_id=did, amort=kr(100), interest=0)
        self.add("reserve_alloc", f"Re{bad}sa", kr(200), account_id=account)
        self.add("reserve_payment", f"Bil{bad}jett", kr(50), account_id=account)
        self.add("savings_transfer", "Spar", kr(300), account_id=saving)
        self.conn.execute("UPDATE months SET note=?", (f"Må{bad}nad",))
        data, warnings = xlsx_export.build_with_warnings(self.conn, 2025)
        self.assertEqual(len(warnings), 1)
        self.assertIn("1!B4", warnings[0])
        wb = openpyxl.load_workbook(io.BytesIO(data))
        self.assertEqual((wb["1"]["B4"].value, len(wb.sheetnames)), ("Lön", 19))
        self.assertEqual(wb["ÄNDRA!!"]["A3"].value, warnings[0])
        p = self.preview(data, 2030)
        self.assertFalse(self.flags(p, "loan_link", "account_link"))
        self.commit(p)
        self.assertEqual({i["kind"]: (i["account_id"], i["debt_id"]) for i in self.items(2030)}, {
            "net_salary": (None, None), "bill": (None, None), "debt_payment": (None, did), "reserve_alloc": (account, None),
            "reserve_payment": (account, None), "savings_transfer": (saving, None)})
        self.assertTrue(self.conn.execute("SELECT name FROM accounts WHERE id=?", (account,)).fetchone()[0].count(bad))
        self.c.setup()
        self.assertEqual(self.c.req("GET", "/api/export/2025.xlsx")[0], 200)

    def test_21_varningen_upprepas_inte_i_nasta_export(self):
        self.add("bill", "Hy\x01ra", kr(5000))
        self.commit(self.preview(self.export(), 2025), strategy="merge")
        self.conn.execute("UPDATE items SET label='Hyra'")
        cells = [c.value for r in openpyxl.load_workbook(io.BytesIO(self.export()))["ÄNDRA!!"].iter_rows() for c in r]
        self.assertFalse([c for c in cells if c and "Osynliga" in c])

    def test_21_vanlig_text_ror_vi_inte(self):
        self.assertEqual(clean_text("Åäö – 🏠\trad\n2"), "Åäö – 🏠\trad\n2")
        self.assertEqual(clean_text("a\x00b\x0bc\x1fd\ud800e\uffff"), "abcde")
        self.assertEqual(xlsx_export.build_with_warnings(self.conn, 2025)[1], [])

    def test_val_via_api(self):
        self.c.setup()
        raw = save_with_cache(self.loans(("Banklån", 100000), ("Banklån", 50000)))
        code, p, _ = self.c.req("POST", "/api/import/preview?year=2025", raw=raw)
        self.assertEqual(code, 200, p)
        choices = {f["id"]: f["default"] for f in p["flags"] if f["options"]}
        code, answer, _ = self.c.req("POST", "/api/import/commit", {"token": p["token"], "decisions": choices})
        self.assertEqual(code, 400, answer)
        self.assertIn("Banklån", answer["error"])
        for n, f in enumerate((f for f in p["flags"] if f["type"] == "loan_link"), 1):
            choices[f["id"]] = self.option(f, f"({n})")
        code, answer, _ = self.c.req("POST", "/api/import/commit", {"token": p["token"], "decisions": choices})
        self.assertEqual((code, answer["summary"]["debt_balances"]), (200, 2), answer)


if __name__ == "__main__":
    unittest.main()
