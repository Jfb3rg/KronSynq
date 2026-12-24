"""Regressionstester för KRAV.md mot 8313/min-ekonomis Python-gränssnitt.

Omfattning: månadsbudget och formler, reserver, skulder, månadsbyte med befintliga
``calc.copy_month``/``calc.sync_subscriptions``, abonnemang och Excel (import, kontrollceller,
flaggor, dubblettskydd, ångra, export och återimport). Det nya kopierings-API:t testas inte här.

All data är fiktiv och skapas i testerna. Ingen nätverkstrafik, inga verkliga aviseringar.
Varje test får en egen tillfällig SQLite-databas.

Körning från repots rot (där paketet ``app`` finns):

    python -B -m unittest tests.test_regression -v

Mot referenskoden utanför repot (läser bara, skriver inget där om -B används):

    KRONSYNQ_APP_ROOT=/sökväg/till/8313/min-ekonomi python -B -m unittest tests.test_regression -v

"""
import datetime as dt
import hashlib
import io
import os
import shutil
import sys
import tempfile
import unittest

_ROOT = os.environ.get("KRONSYNQ_APP_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

try:
    import openpyxl
    from app import calc, db, money, subs, xlsx_export, xlsx_import
    from app.xlsx_util import save_with_cache
except ImportError as _err:  # pragma: no cover - endast när appen ännu inte finns i repot
    raise unittest.SkipTest(f"KronSynq-appen (paketet app med 8313-gränssnittet) kunde inte importeras från "
                            f"{_ROOT}: {_err}. Sätt KRONSYNQ_APP_ROOT eller kör från repots rot.")

D = dt.date


def kr(x):
    """Kronor till ören (heltal)."""
    return int(round(x * 100))


def txt(s):
    """Normalisera hårda/smala mellanslag (tusentalsavgränsare) till vanliga för jämförelse."""
    return s.replace("\xa0", " ").replace("\u202f", " ")


# ---------------------------------------------------------------------------
# Gemensam testbas
# ---------------------------------------------------------------------------

class DbTestCase(unittest.TestCase):
    """Isolerad databas i en tillfällig katalog per test."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="kronsynq-regr-")
        self._old_data = os.environ.get("DATA_DIR")
        os.environ["DATA_DIR"] = self.tmp
        self.path = os.path.join(self.tmp, "test.sqlite")
        db.init_db(self.path)
        self.conn = db.connect(self.path)
        self.tax = db.reserve_id(self.conn, "tax")
        self.transport = db.reserve_id(self.conn, "transport")

    def tearDown(self):
        self.conn.close()
        if self._old_data is None:
            os.environ.pop("DATA_DIR", None)
        else:
            os.environ["DATA_DIR"] = self._old_data
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- hjälp ---
    def add(self, y, m, kind, label, amount, **kw):
        mid, _ = db.get_or_create_month(self.conn, y, m)
        cols = {"month_id": mid, "kind": kind, "label": label, "budget": amount,
                "series_key": kw.pop("series_key", db.new_series()), **kw}
        cur = self.conn.execute(f"INSERT INTO items({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})",
                                list(cols.values()))
        return cur.lastrowid

    def set_month(self, y, m, gross=None, living=None):
        mid, _ = db.get_or_create_month(self.conn, y, m)
        if gross is not None:
            self.conn.execute("UPDATE months SET gross=? WHERE id=?", (gross, mid))
        if living is not None:
            self.conn.execute("UPDATE months SET living_budget=? WHERE id=?", (living, mid))
        return mid

    def acceptance_month(self, y=2025, m=1):
        """KRAV acceptansprov 1: brutto 40 000, netto 30 000 + 2 000, räkningar 12 000/600/2 400."""
        self.set_month(y, m, gross=kr(40000), living=kr(10000))
        self.add(y, m, "net_salary", "Lön", kr(30000), pay_day=25)
        self.add(y, m, "other_income", "Övrigt netto", kr(2000))
        self.add(y, m, "bill", "Hyra", kr(12000), category="Boende", method="e-faktura", note="fiktiv", sort=3)
        self.add(y, m, "card_sub", "Streamingtjänst", kr(600), method="kort", sort=4)
        self.add(y, m, "autogiro", "Försäkring", kr(2400), method="autogiro", sort=5)
        self.add(y, m, "reserve_alloc", "Transport", kr(2000), account_id=self.transport)
        self.add(y, m, "reserve_alloc", "Fordonsskatt", kr(500), account_id=self.tax)

    def summary(self, y, m):
        return calc.month_summary(self.conn, y, m)[2]

    def items(self, y, m):
        return calc.load_month(self.conn, y, m)[1]

    def set_opening(self, account_id, amount, y, m):
        self.conn.execute("UPDATE accounts SET opening=?, opening_year=?, opening_month=? WHERE id=?",
                          (amount, y, m, account_id))

    def add_sub(self, name, cycle, start, amount, currency="SEK", end=None):
        sid = self.conn.execute("INSERT INTO subscriptions(name, cycle, start_date, end_date) VALUES(?,?,?,?)",
                                (name, cycle, start, end)).lastrowid
        self.conn.execute("INSERT INTO sub_prices(sub_id, valid_from, amount, currency) VALUES(?,?,?,?)",
                          (sid, start, amount, currency))
        return sid


# ---------------------------------------------------------------------------
# 1. Månadsbudget, formler och belopp i ören
# ---------------------------------------------------------------------------

class KravManadsbudgetTest(DbTestCase):
    def test_acceptansprov_1(self):
        self.acceptance_month()
        s = self.summary(2025, 1)
        self.assertEqual(s["gross"], kr(40000))
        self.assertEqual(s["income_total"], kr(32000), "bruttolön får inte ingå i netto")
        self.assertEqual(s["bills_total"], kr(15000))
        self.assertEqual(s["bills"], {"fixed": kr(12000), "subs": kr(600), "autogiro": kr(2400)})
        self.assertEqual(s["left"], kr(17000))
        self.assertEqual(s["allocs"]["transport"], kr(2000))
        self.assertEqual(s["allocs"]["tax"], kr(500))
        self.assertEqual(s["disposable"], kr(14500))
        self.assertEqual(s["living_budget"], kr(10000))
        self.assertEqual(s["weeks"], 4)
        self.assertEqual(s["per_week"], kr(2500))
        self.assertEqual(s["extra"], kr(4500))

    def test_formel_finns_for_varje_summa(self):
        self.acceptance_month()
        fx = self.summary(2025, 1)["formulas"]
        for key, result in (("income", kr(32000)), ("bills", kr(15000)), ("left", kr(17000)),
                            ("disposable", kr(14500)), ("extra", kr(4500)), ("per_week", kr(2500))):
            self.assertEqual(fx[key]["result"], result, key)
            self.assertIn(money.fmt(result), fx[key]["text"], key)
        self.assertIn("Skattereserv 500,00 kr", txt(fx["disposable"]["text"]))
        self.assertIn("Transport 2 000,00 kr", txt(fx["disposable"]["text"]))
        # termerna ska gå att räkna om till resultatet
        for key in ("income", "bills", "left", "disposable", "extra"):
            t = sum(x["amount"] if x["sign"] == "+" else -x["amount"] for x in fx[key]["terms"])
            self.assertEqual(t, fx[key]["result"], key)

    def test_oren_och_svensk_formatering(self):
        self.assertEqual(money.to_ore("1 234,56"), 123456)
        self.assertEqual(money.to_ore("−500 kr"), -50000)
        self.assertEqual(money.to_ore(0.1 + 0.2), 30)
        self.assertEqual(money.to_ore("0,005"), 1)  # avrundning half-up
        self.assertEqual(txt(money.fmt(kr(14500))), "14 500,00 kr")
        self.assertEqual(txt(money.fmt(kr(-2000))), "−2 000,00 kr")
        self.assertNotIn("-", money.fmt(kr(-2000)), "typografiskt minustecken, inte bindestreck")
        self.assertEqual(money.fmt(None), "okänt")
        with self.assertRaises(money.AmountError):
            money.to_ore("12,3,4")

    def test_oresbelopp_summeras_exakt(self):
        for _ in range(10):
            self.add(2025, 1, "bill", "Tio öre", 10)
        self.add(2025, 1, "net_salary", "Lön", kr(0.01))
        s = self.summary(2025, 1)
        self.assertEqual(s["bills_total"], 100)
        self.assertEqual(s["left"], 1 - 100)

    def test_underskott_visas_med_minustecken(self):
        self.set_month(2025, 1, living=kr(5000))
        self.add(2025, 1, "net_salary", "Lön", kr(10000))
        self.add(2025, 1, "bill", "Hyra", kr(12000))
        s = self.summary(2025, 1)
        self.assertEqual(s["left"], kr(-2000))
        self.assertEqual(s["extra"], kr(-7000))
        self.assertTrue(txt(s["formulas"]["left"]["text"]).endswith("−2 000,00 kr"))
        self.assertTrue(txt(s["formulas"]["extra"]["text"]).endswith("−7 000,00 kr"))

    def test_utfall_ersatter_budget_och_kvar_att_betala(self):
        self.add(2025, 1, "net_salary", "Lön", kr(20000))
        el = self.add(2025, 1, "bill", "El", kr(700))
        self.add(2025, 1, "bill", "Hyra", kr(8000), paid=1)
        self.conn.execute("UPDATE items SET actual=? WHERE id=?", (kr(820), el))
        s = self.summary(2025, 1)
        self.assertEqual(s["budget_bills"], kr(8700), "budget visas separat")
        self.assertEqual(s["bills_total"], kr(8820), "utfall används när det finns")
        self.assertEqual(s["remaining"], kr(820), "kvar att betala = obetalda poster")
        self.assertEqual(s["paid_total"], kr(8000))
        self.assertEqual(s["unpaid_count"], 1)

    def test_tom_manad_skiljs_fran_nollsaldo(self):
        self.set_month(2025, 2)  # finns men är tom (noll)
        m_missing, items_missing = calc.load_month(self.conn, 2025, 1)
        m_zero, _ = calc.load_month(self.conn, 2025, 2)
        self.assertIsNone(m_missing)
        self.assertEqual(items_missing, [])
        self.assertIsNotNone(m_zero)
        y = calc.year_summary(self.conn, 2025)
        self.assertFalse(y["months"][0]["exists"])
        self.assertTrue(y["months"][1]["exists"])
        self.assertEqual(y["months"][1]["disposable"], 0)

    def test_sparande_skiljs_fran_forbrukning(self):
        self.add(2025, 1, "net_salary", "Lön", kr(20000))
        self.add(2025, 1, "savings_transfer", "Buffertspar", kr(1000))
        self.add(2025, 1, "autogiro", "Larm", kr(400))
        s = self.summary(2025, 1)
        self.assertEqual(s["bills"]["autogiro"], kr(1400))
        self.assertEqual(s["savings_part"], kr(1000))
        self.assertEqual(s["consumption_part"], kr(400))

    def test_kreditkortsfaktura_belastar_inte_budget_igen(self):
        self.add(2025, 1, "net_salary", "Lön", kr(20000))
        self.add(2025, 1, "card_sub", "Spel", kr(100), method="kreditkort")
        self.add(2025, 1, "bill", "Hyra", kr(5000))
        self.add(2025, 1, "card_invoice", "Kortfaktura", kr(900), recurring=0)
        s = self.summary(2025, 1)
        self.assertEqual(s["bills_total"], kr(5100))
        self.assertEqual(s["disposable"], kr(14900))
        cf = s["cashflow"]
        self.assertEqual(cf["on_credit_card"], kr(100))
        self.assertEqual(cf["bills_from_bank"], kr(5000))
        self.assertEqual(cf["card_invoices"], kr(900))

    def test_arsvy_summerar_och_drill_down(self):
        self.acceptance_month(2025, 1)
        self.acceptance_month(2025, 2)
        self.acceptance_month(2024, 1)
        y = calc.year_summary(self.conn, 2025)
        self.assertEqual(len(y["months"]), 12)
        self.assertEqual(y["totals"]["income_total"], kr(64000))
        self.assertEqual(y["totals"]["disposable"], kr(29000))
        rows = calc.drill(self.conn, 2025, "bills_total")
        self.assertEqual(sum(calc.eff(i) for i in rows), y["totals"]["bills_total"])
        self.assertEqual({(r["year"], r["month"]) for r in rows}, {(2025, 1), (2025, 2)})


# ---------------------------------------------------------------------------
# 2. Reserver, kassaflöde och skulder
# ---------------------------------------------------------------------------

class KravReservTest(DbTestCase):
    def test_acceptansprov_2_betalning_ur_reserv(self):
        self.acceptance_month()
        self.set_opening(self.tax, kr(1500), 2025, 1)
        self.add(2025, 1, "reserve_payment", "Fordonsskatt", kr(1500), account_id=self.tax, recurring=0)
        s = self.summary(2025, 1)
        self.assertEqual(s["disposable"], kr(14500), "betalning ur reserv får inte belasta disponibelt igen")
        self.assertEqual(s["bills_total"], kr(15000))
        self.assertEqual(s["cashflow"]["reserve_payments"], kr(1500), "verklig betalning syns i kassaflödet")
        led = calc.account_ledger(self.conn, self.tax)
        self.assertEqual(led["rows"][0]["opening"], kr(1500))
        self.assertEqual(led["rows"][0]["closing"], kr(500))
        self.assertEqual(s["warnings"], [])

    def test_kassaflode_minskar_bank_med_betalningen(self):
        self.acceptance_month()
        self.set_opening(self.tax, kr(1500), 2025, 1)
        self.add(2025, 1, "reserve_payment", "Fordonsskatt", kr(1500), account_id=self.tax, recurring=0)
        cf = self.summary(2025, 1)["cashflow"]
        # 32 000 in − 15 000 räkningar − 1 500 ur reserv − 10 000 levnad = 5 500
        self.assertEqual(cf["out"], kr(26500))
        self.assertEqual(cf["net"], kr(5500))
        self.assertEqual(cf["allocations_internal"], kr(2500), "avsättningar är interna, inte utflöde")

    def test_tre_manader_fordonsskatt(self):
        """START.md: 500 kr i tre månader och 1 500 kr ur reserv månad tre."""
        self.set_opening(self.tax, 0, 2025, 1)
        disp = []
        for m in (1, 2, 3):
            self.acceptance_month(2025, m)
            if m == 3:
                self.add(2025, m, "reserve_payment", "Fordonsskatt", kr(1500), account_id=self.tax, recurring=0)
            disp.append(self.summary(2025, m)["disposable"])
        self.assertEqual(disp, [kr(14500)] * 3, "disponibelt minskar bara med 500 per månad, även månad tre")
        led = calc.account_ledger(self.conn, self.tax)
        self.assertEqual([r["closing"] for r in led["rows"]], [kr(500), kr(1000), 0])
        y = calc.year_summary(self.conn, 2025)
        self.assertEqual(y["tax_paid"], kr(1500), "årets faktiska skattekostnad")
        self.assertEqual(y["tax_alloc"], kr(1500))
        self.assertEqual(y["totals"]["allocs_total"], kr(1500 + 3 * 2000))
        self.assertEqual(y["totals"]["bills_total"], kr(3 * 15000), "överföring till reserv är ingen extra kostnad")
        self.assertEqual(y["totals"]["reserve_payments"], kr(1500))

    def test_reserv_over_arsskifte(self):
        self.set_opening(self.tax, 0, 2025, 11)
        for (y, m) in ((2025, 11), (2025, 12), (2026, 1)):
            self.add(y, m, "reserve_alloc", "Fordonsskatt", kr(500), account_id=self.tax)
        self.add(2026, 1, "reserve_payment", "Fordonsskatt", kr(1500), account_id=self.tax, recurring=0)
        led = calc.account_ledger(self.conn, self.tax)
        self.assertEqual([(r["year"], r["month"], r["closing"]) for r in led["rows"]],
                         [(2025, 11, kr(500)), (2025, 12, kr(1000)), (2026, 1, 0)])
        self.assertEqual(calc.year_summary(self.conn, 2025)["tax_paid"], 0)
        self.assertEqual(calc.year_summary(self.conn, 2026)["tax_paid"], kr(1500))

    def test_transportreserv_foljs_manad_for_manad(self):
        self.set_opening(self.transport, kr(100), 2025, 1)
        for m in (1, 2, 3):
            self.add(2025, m, "reserve_alloc", "Transport", kr(2000), account_id=self.transport)
        self.add(2025, 2, "reserve_payment", "Däckbyte", kr(3000), account_id=self.transport, recurring=0)
        rows = calc.account_ledger(self.conn, self.transport)["rows"]
        self.assertEqual([(r["opening"], r["added"], r["paid"], r["closing"]) for r in rows],
                         [(kr(100), kr(2000), 0, kr(2100)),
                          (kr(2100), kr(2000), kr(3000), kr(1100)),
                          (kr(1100), kr(2000), 0, kr(3100))])

    def test_saknat_ingangssaldo_ar_okant_inte_noll(self):
        self.add(2025, 1, "reserve_alloc", "Fordonsskatt", kr(500), account_id=self.tax)
        self.add(2025, 1, "reserve_payment", "Fordonsskatt", kr(1500), account_id=self.tax, recurring=0)
        led = calc.account_ledger(self.conn, self.tax)
        self.assertIsNone(led["balance"])
        self.assertIsNone(led["rows"][0]["closing"])
        w = self.summary(2025, 1)["warnings"]
        self.assertEqual([x["type"] for x in w], ["reserve_unknown"])

    def test_underskott_ger_fraga(self):
        self.set_opening(self.tax, 0, 2025, 1)
        self.add(2025, 1, "reserve_alloc", "Fordonsskatt", kr(500), account_id=self.tax)
        self.add(2025, 1, "reserve_payment", "Fordonsskatt", kr(1500), account_id=self.tax, recurring=0)
        w = self.summary(2025, 1)["warnings"]
        self.assertEqual(w[0]["type"], "reserve_shortage")
        self.assertEqual(w[0]["shortage"], kr(1000))
        self.assertIn("−1 000,00 kr", txt(w[0]["text"]))


class KravSkuldTest(DbTestCase):
    def test_acceptansprov_skuld(self):
        did = self.conn.execute("INSERT INTO debts(name, opening, opening_year, opening_month) "
                                "VALUES('Fiktivt billån', ?, 2025, 1)", (kr(20000),)).lastrowid
        self.add(2025, 1, "debt_payment", "Billån", calc.debt_payment_amount(kr(800), kr(200)),
                 debt_id=did, amort=kr(800), interest=kr(200))
        led = calc.debt_ledger(self.conn, did)
        self.assertEqual(led["balance"], kr(19200), "endast amorteringen minskar skulden")
        self.assertEqual(led["rows"][0]["paid"], kr(1000))
        s = self.summary(2025, 1)
        self.assertEqual(s["bills_total"], kr(1000), "utbetalt = amortering + ränta")
        self.assertEqual(s["debt_part"], kr(1000))

    def test_avlast_saldo_har_foretrade(self):
        did = self.conn.execute("INSERT INTO debts(name, opening, opening_year, opening_month) "
                                "VALUES('Kredit', ?, 2025, 1)", (kr(10000),)).lastrowid
        for m in (1, 2, 3):
            self.add(2025, m, "debt_payment", "Kredit", kr(600), debt_id=did, amort=kr(500), interest=kr(100))
        self.conn.execute("INSERT INTO debt_balances(debt_id, year, month, balance) VALUES(?,?,?,?)",
                          (did, 2025, 2, kr(8800)))
        rows = calc.debt_ledger(self.conn, did)["rows"]
        self.assertEqual([(r["closing"], r["source"]) for r in rows],
                         [(kr(9500), "beräknat"), (kr(8800), "avläst"), (kr(8300), "beräknat")])
        y = calc.year_summary(self.conn, 2025)
        self.assertEqual(y["balances"]["debts"][0]["balance"], kr(8300), "senaste saldo i årsvyn")


# ---------------------------------------------------------------------------
# 3. Månadsbyte med befintligt calc.copy_month
# ---------------------------------------------------------------------------

class KravManadsbyteTest(DbTestCase):
    def snapshot(self, y, m):
        mid = self.conn.execute("SELECT id FROM months WHERE year=? AND month=?", (y, m)).fetchone()[0]
        mo = dict(self.conn.execute("SELECT * FROM months WHERE id=?", (mid,)).fetchone())
        its = [dict(r) for r in self.conn.execute("SELECT * FROM items WHERE month_id=? ORDER BY id", (mid,))]
        for it in its:
            it.pop("series_key")  # 8313 tilldelar seriekod till källposten vid första kopiering
        return mo, its

    def test_kopia_lamnar_historik_och_nollstaller_status(self):
        self.acceptance_month(2025, 1)
        self.conn.execute("UPDATE items SET paid=1, actual=budget+100")
        before = self.snapshot(2025, 1)
        before_sum = self.summary(2025, 1)
        r = calc.copy_month(self.conn, (2025, 1), (2025, 2))
        self.assertTrue(r["created"])
        new = self.items(2025, 2)
        self.assertEqual(len(new), 7)
        self.assertTrue(all(i["paid"] == 0 and i["actual"] is None for i in new))
        self.assertEqual(self.snapshot(2025, 1), before, "källmånaden får inte ändras")
        # redigering i nya månaden lämnar föregående orörd
        self.conn.execute("UPDATE items SET budget=? WHERE id=?", (kr(9999), new[0]["id"]))
        self.assertEqual(self.snapshot(2025, 1), before)
        self.assertEqual(self.summary(2025, 1), before_sum)

    def test_kopia_behaller_kategori_ordning_betalsatt_kommentar(self):
        self.acceptance_month(2025, 1)
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        src = {i["label"]: i for i in self.items(2025, 1)}
        for it in self.items(2025, 2):
            s = src[it["label"]]
            for f in ("kind", "category", "budget", "method", "note", "sort", "pay_day", "account_id"):
                self.assertEqual(it[f], s[f], f"{it['label']}.{f}")
        mo = calc.load_month(self.conn, 2025, 2)[0]
        self.assertEqual((mo["gross"], mo["living_budget"]), (kr(40000), kr(10000)))
        self.assertEqual(self.summary(2025, 2)["disposable"], kr(14500))

    def test_upprepad_kopiering_ger_inga_dubbletter_och_skriver_inte_over(self):
        self.acceptance_month(2025, 1)
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        first = self.items(2025, 2)
        self.conn.execute("UPDATE items SET budget=1 WHERE id=?", (first[0]["id"],))
        self.conn.execute("UPDATE months SET living_budget=? WHERE year=2025 AND month=2", (kr(8000),))
        r2 = calc.copy_month(self.conn, (2025, 1), (2025, 2))
        self.assertFalse(r2["created"])
        self.assertEqual(r2["added"], 0)
        again = self.items(2025, 2)
        self.assertEqual(len(again), len(first))
        self.assertEqual(again[0]["budget"], 1, "ändrad post i målmånaden får inte skrivas över")
        self.assertEqual(calc.load_month(self.conn, 2025, 2)[0]["living_budget"], kr(8000))

    def test_komplettering_av_befintlig_manad(self):
        self.acceptance_month(2025, 1)
        self.add(2025, 2, "bill", "Egen post i februari", kr(123))
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        labels = [i["label"] for i in self.items(2025, 2)]
        self.assertIn("Egen post i februari", labels)
        self.assertEqual(len(labels), 8)

    def test_december_till_januari(self):
        self.acceptance_month(2025, 12)
        self.conn.execute("UPDATE items SET due_date='2025-12-27' WHERE kind='bill'")
        r = calc.copy_month(self.conn, (2025, 12), (2026, 1))
        self.assertTrue(r["created"])
        bill = next(i for i in self.items(2026, 1) if i["kind"] == "bill")
        self.assertEqual(bill["due_date"], "2026-01-27")
        self.assertEqual(calc.year_summary(self.conn, 2025)["totals"]["disposable"], kr(14500))
        self.assertEqual(calc.year_summary(self.conn, 2026)["totals"]["disposable"], kr(14500))

    def test_forfallodag_kort_februari_och_skottar(self):
        self.add(2025, 1, "bill", "Hyra", kr(8000), due_date="2025-01-31")
        self.add(2024, 1, "bill", "Hyra", kr(8000), due_date="2024-01-31")
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        calc.copy_month(self.conn, (2024, 1), (2024, 2))
        self.assertEqual(self.items(2025, 2)[0]["due_date"], "2025-02-28")
        self.assertEqual(self.items(2024, 2)[0]["due_date"], "2024-02-29")

    def test_forfallodag_ursprunglig_dag_aterstalls_i_langre_manad(self):
        self.add(2025, 1, "bill", "Hyra", kr(8000), due_date="2025-01-31")
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        calc.copy_month(self.conn, (2025, 2), (2025, 3))
        calc.copy_month(self.conn, (2025, 3), (2025, 4))
        self.assertEqual(self.items(2025, 2)[0]["due_date"], "2025-02-28")
        self.assertEqual(self.items(2025, 3)[0]["due_date"], "2025-03-31")
        self.assertEqual(self.items(2025, 4)[0]["due_date"], "2025-04-30")

    def test_ingaende_reservsaldo_raknas_fram_fran_foregaende_avslut(self):
        self.set_opening(self.tax, 0, 2025, 1)
        self.acceptance_month(2025, 1)
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        calc.copy_month(self.conn, (2025, 2), (2025, 3))
        rows = calc.account_ledger(self.conn, self.tax)["rows"]
        self.assertEqual([(r["opening"], r["closing"]) for r in rows],
                         [(0, kr(500)), (kr(500), kr(1000)), (kr(1000), kr(1500))])

    def test_engangs_uttag_och_kortfaktura_kopieras_inte(self):
        self.acceptance_month(2025, 1)
        self.add(2025, 1, "reserve_payment", "Fordonsskatt", kr(1500), account_id=self.tax, recurring=0)
        self.add(2025, 1, "card_invoice", "Kortfaktura", kr(900), recurring=0)
        self.add(2025, 1, "bill", "Engångsköp", kr(499), recurring=0)
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        kinds = [i["kind"] for i in self.items(2025, 2)]
        labels = [i["label"] for i in self.items(2025, 2)]
        self.assertNotIn("reserve_payment", kinds)
        self.assertNotIn("card_invoice", kinds)
        self.assertNotIn("Engångsköp", labels)

    def test_reservuttag_och_engangsfaktura_utelamnas_aterkommande_faktura_far_bara_budget(self):
        self.acceptance_month(2025, 1)
        self.add(2025, 1, "reserve_payment", "Fordonsskatt", kr(1500), account_id=self.tax, recurring=1)
        # API och formulär sätter recurring=0 på en ny kortfaktura tills användaren väljer annat.
        self.add(2025, 1, "card_invoice", "Kortfaktura", kr(900), recurring=0)
        self.add(2025, 1, "card_invoice", "Återkommande", kr(500), recurring=1, paid=1, actual=kr(400))
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        copied = self.items(2025, 2)
        self.assertNotIn("reserve_payment", [i["kind"] for i in copied])
        self.assertEqual([(i["label"], i["budget"], i["actual"], i["paid"])
                          for i in copied if i["kind"] == "card_invoice"],
                         [("Återkommande", kr(500), None, 0)])

    def test_skuld_kopieras_som_planerad_betalning_inte_som_saldo(self):
        did = self.conn.execute("INSERT INTO debts(name, opening, opening_year, opening_month) "
                                "VALUES('Lån', ?, 2025, 1)", (kr(20000),)).lastrowid
        self.add(2025, 1, "debt_payment", "Lån", kr(1000), debt_id=did, amort=kr(800), interest=kr(200))
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        it = self.items(2025, 2)[0]
        self.assertEqual((it["debt_id"], it["amort"], it["interest"], it["budget"]), (did, kr(800), kr(200), kr(1000)))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM debt_balances").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM debts").fetchone()[0], 1)
        self.assertEqual(calc.debt_ledger(self.conn, did)["balance"], kr(18400))

    def test_abonnemang_dupliceras_inte_och_intervall_respekteras(self):
        self.add_sub("Månadstjänst", "month", "2025-01-15", kr(99))
        self.add_sub("Årsavgift", "year", "2025-01-20", kr(1200))
        self.add_sub("Kvartalstjänst", "quarter", "2025-01-05", kr(300))
        calc.sync_subscriptions(self.conn, 2025, 1)
        self.assertEqual(self.summary(2025, 1)["bills"]["subs"], kr(99 + 1200 + 300))
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        calc.copy_month(self.conn, (2025, 1), (2025, 2))
        feb = [i for i in self.items(2025, 2) if i["subscription_id"]]
        self.assertEqual([(i["label"], i["due_date"]) for i in feb], [("Månadstjänst", "2025-02-15")])
        calc.copy_month(self.conn, (2025, 2), (2025, 3))
        calc.copy_month(self.conn, (2025, 3), (2025, 4))
        apr = sorted((i["label"], i["due_date"]) for i in self.items(2025, 4) if i["subscription_id"])
        self.assertEqual(apr, [("Kvartalstjänst", "2025-04-05"), ("Månadstjänst", "2025-04-15")])
        n_year = self.conn.execute("SELECT COUNT(*) FROM items i JOIN subscriptions s ON s.id=i.subscription_id "
                                   "WHERE s.cycle='year'").fetchone()[0]
        self.assertEqual(n_year, 1)

    def test_kalla_som_saknas_skriver_inget(self):
        with self.assertRaises(ValueError):
            with db.tx(self.conn):
                calc.copy_month(self.conn, (2025, 1), (2025, 2))
        self.assertIsNone(calc.load_month(self.conn, 2025, 2)[0])


# ---------------------------------------------------------------------------
# 4. Abonnemang
# ---------------------------------------------------------------------------

class KravAbonnemangSchemaTest(unittest.TestCase):
    def test_arsavgift_en_betalning_och_jamforbar_manadskostnad(self):
        s = {"cycle": "year", "start_date": "2025-03-01"}
        self.assertEqual(subs.charge_dates(s, D(2025, 1, 1), D(2025, 12, 31)), [D(2025, 3, 1)])
        self.assertEqual(subs.comparable_monthly("year", kr(1200)), kr(100))
        self.assertEqual(subs.comparable_monthly("quarter", kr(300)), kr(100))
        self.assertEqual(subs.comparable_monthly("month", kr(99)), kr(99))

    def test_livstid_och_engang_fornyas_aldrig(self):
        for cycle in ("lifetime", "once"):
            s = {"cycle": cycle, "start_date": "2025-12-31"}
            self.assertEqual(subs.charge_dates(s, D(2025, 1, 1), D(2040, 12, 31)), [D(2025, 12, 31)], cycle)
            self.assertIsNone(subs.next_charge(s, D(2026, 1, 1)), cycle)
            self.assertEqual(subs.comparable_monthly(cycle, kr(999)), 0, cycle)
            self.assertIsNone(subs.cancel_deadline(s, D(2025, 6, 1)), cycle)

    def test_manad_over_kort_februari_och_arsskifte(self):
        s = {"cycle": "month", "start_date": "2024-12-31"}
        self.assertEqual(subs.charge_dates(s, D(2024, 12, 1), D(2025, 4, 30)),
                         [D(2024, 12, 31), D(2025, 1, 31), D(2025, 2, 28), D(2025, 3, 31), D(2025, 4, 30)])

    def test_kvartal_behaller_ursprunglig_dag(self):
        s = {"cycle": "quarter", "start_date": "2024-11-30"}
        self.assertEqual(subs.charge_dates(s, D(2025, 1, 1), D(2025, 12, 31)),
                         [D(2025, 2, 28), D(2025, 5, 30), D(2025, 8, 30), D(2025, 11, 30)])

    def test_skottdag_arsvis(self):
        s = {"cycle": "year", "start_date": "2024-02-29"}
        self.assertEqual(subs.charge_dates(s, D(2025, 1, 1), D(2028, 12, 31)),
                         [D(2025, 2, 28), D(2026, 2, 28), D(2027, 2, 28), D(2028, 2, 29)])

    def test_uppsagt_debiteras_inte_efter_slutdatum(self):
        s = {"cycle": "month", "start_date": "2025-01-05", "end_date": "2025-03-31", "cancelled_on": "2025-02-10"}
        self.assertEqual(len(subs.charge_dates(s, D(2025, 1, 1), D(2025, 12, 31))), 3)
        self.assertIsNone(subs.next_charge(s, D(2025, 4, 1)))

    def test_uppsagningsdatum_fore_fornyelse(self):
        s = {"cycle": "year", "start_date": "2024-06-15", "notice_days": 30}
        self.assertEqual(subs.next_charge(s, D(2025, 1, 1)), D(2025, 6, 15))
        self.assertEqual(subs.cancel_deadline(s, D(2025, 1, 1)), D(2025, 5, 16))


class KravAbonnemangDbTest(DbTestCase):
    def test_arsavgift_debiteras_en_gang_over_aret(self):
        self.add_sub("Årsavgift", "year", "2025-03-01", kr(1200))
        per_month = []
        for m in range(1, 13):
            calc.sync_subscriptions(self.conn, 2025, m)
            calc.sync_subscriptions(self.conn, 2025, m)  # idempotent
            per_month.append(self.summary(2025, m)["bills"]["subs"])
        self.assertEqual(per_month, [0, 0, kr(1200)] + [0] * 9, "faktisk debitering visas i rätt månad")
        self.assertEqual(sum(per_month), kr(1200))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], 1)

    def test_livstid_debiteras_en_gang_over_flera_ar(self):
        self.add_sub("Livstidslicens", "lifetime", "2025-12-15", kr(2500))
        for y in (2025, 2026, 2027):
            for m in range(1, 13):
                calc.sync_subscriptions(self.conn, y, m)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], 1)

    def test_prisandring_lamnar_historik_orord(self):
        sid = self.add_sub("Streaming", "month", "2025-01-10", kr(129))
        calc.sync_subscriptions(self.conn, 2025, 1)
        calc.sync_subscriptions(self.conn, 2025, 2)
        self.conn.execute("INSERT INTO sub_prices(sub_id, valid_from, amount, currency) VALUES(?,?,?,?)",
                          (sid, "2025-03-01", kr(149), "SEK"))
        # även en retroaktiv prisändring ska lämna redan skapade debiteringar orörda
        self.conn.execute("INSERT INTO sub_prices(sub_id, valid_from, amount, currency) VALUES(?,?,?,?)",
                          (sid, "2025-01-01", kr(139), "SEK"))
        for m in (1, 2, 3):
            calc.sync_subscriptions(self.conn, 2025, m)
        b = [self.summary(2025, m)["bills"]["subs"] for m in (1, 2, 3)]
        self.assertEqual(b, [kr(129), kr(129), kr(149)])

    def test_valuta_med_last_daterad_kurs(self):
        self.conn.execute("INSERT INTO fx_rates(currency, date, rate_micro) VALUES('EUR','2025-01-01', 11000000)")
        self.add_sub("Molntjänst", "month", "2025-01-15", 1000, "EUR")  # 10,00 EUR
        calc.sync_subscriptions(self.conn, 2025, 1)
        it = self.conn.execute("SELECT * FROM items").fetchone()
        self.assertEqual(it["budget"], kr(110))
        self.assertEqual((it["orig_amount"], it["orig_currency"]), (1000, "EUR"))
        self.assertEqual(self.conn.execute("SELECT locked FROM fx_rates WHERE id=?",
                                           (it["fx_rate_id"],)).fetchone()[0], 1)
        self.conn.execute("INSERT INTO fx_rates(currency, date, rate_micro) VALUES('EUR','2025-02-01', 12000000)")
        calc.sync_subscriptions(self.conn, 2025, 2)
        self.assertEqual([r[0] for r in self.conn.execute("SELECT budget FROM items ORDER BY due_date")],
                         [kr(110), kr(120)])

    def test_reservkurs_anvands_och_lases_utan_extern_hamtning(self):
        self.assertEqual(db.get_setting(self.conn, "fx_auto_enabled"), "0", "automatisk kurs avstängd som standard")
        for cur in ("USD", "GBP"):
            self.add_sub(f"Köp {cur}", "once", "2025-05-05", 1000, cur)
        calc.sync_subscriptions(self.conn, 2025, 5)
        rows = {r["orig_currency"]: r for r in self.conn.execute("SELECT * FROM items")}
        self.assertEqual(rows["USD"]["budget"], kr(105))
        self.assertEqual(rows["GBP"]["budget"], kr(135))
        for r in rows.values():
            fx = self.conn.execute("SELECT source, locked FROM fx_rates WHERE id=?", (r["fx_rate_id"],)).fetchone()
            self.assertEqual((fx["source"], fx["locked"]), ("reserv", 1))

    def test_kortabonnemang_ar_rakning_inte_kassaflode_dubbelt(self):
        self.add(2025, 1, "net_salary", "Lön", kr(10000))
        self.add_sub("Musik", "month", "2025-01-03", kr(119))
        calc.sync_subscriptions(self.conn, 2025, 1)
        s = self.summary(2025, 1)
        self.assertEqual(s["bills"]["subs"], kr(119))
        self.assertEqual(s["cashflow"]["out"], kr(119))


# ---------------------------------------------------------------------------
# 5. Excel: fiktiv arbetsbok i referensstrukturen
# ---------------------------------------------------------------------------

MONTH_SHEETS = [str(i) for i in range(1, 13)]
SUPPLEMENTARY = ["ÄNDRA!!", "Blad2", "ÅRS Ekonomi", "Spar1", "Underhållstöd", "Unerhåll uträkning avdrag", "Blad1"]
MONTH_NAMES = ["Januari", "Februari", "Mars", "April", "Maj", "Juni", "Juli", "Augusti", "September",
               "Oktober", "November", "December"]
SHEET_ORDER = ["ÄNDRA!!"] + MONTH_SHEETS + SUPPLEMENTARY[1:]

INCOMES = [("Lön netto", 30000, "25:e"), ("Övrig inkomst", 2000, "")]
FIXED = [("Hyra", 7000, "✓"), ("El", 800, ""), ("Hemförsäkring", 400, "*"), ("Bredband", 350, ""),
         ("Telefon", 250, ""), ("Bilförsäkring", 700, ""), ("Avbetalning", 1000, ""), ("Fackavgift", 500, ""),
         ("Busskort", 1000, "")]  # = 12 000
SUBS_ROWS = [("Film", 200, "!"), ("Musik", 150, ""), ("Lagring", 100, ""), ("Tidning", 150, "")]  # = 600
AUTOGIRO = [("Buffertspar", 1000), ("Larm", 600), ("Livförsäkring", 800)]  # = 2 400, varav 1 000 sparande


def make_workbook(months=range(1, 13), h14=None, h15=None, extra_fixed=(), outside=None, no_cache=(),
                  empty_fixed=None, legacy_h33=True):
    """Bygg en helt fiktiv arbetsbok i referensstrukturen (19 blad). Returnerar bytes.

    h14/h15: {månad: (etikett, belopp)}. outside: {månad: (cell, etikett, belopp)}.
    legacy_h33=True ger äldre kalkyl där H33 summerar H2:H32 (inklusive H14:H15).
    """
    h14, h15, outside = h14 or {}, h15 or {}, outside or {}
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for s in SHEET_ORDER:
        wb.create_sheet(s)
    for m in months:
        ws = wb[str(m)]
        ws["B2"], ws["C2"] = "Bruttolön", 40000
        for i, (lab, amt, info) in enumerate(INCOMES):
            ws[f"B{4 + i}"], ws[f"C{4 + i}"] = lab, amt
            if info:
                ws[f"D{4 + i}"] = info
        ws["B15"], ws["C15"] = "Summa inkomster", "=SUM(C4:C14)"
        fixed = list(FIXED) + [(lab, amt, "") for lab, amt in extra_fixed]
        for i, (lab, amt, sym) in enumerate(fixed):
            ws[f"G{2 + i}"], ws[f"H{2 + i}"] = lab, amt
            if sym:
                ws[f"F{2 + i}"] = sym
        if empty_fixed and m in empty_fixed:
            r = 2 + len(fixed)
            ws[f"G{r}"] = empty_fixed[m]
        ws["G14"], ws["G15"] = "Fordonsskatt", "Övrigt"
        if m in h14:
            ws["G14"], ws["H14"] = h14[m]
        if m in h15:
            ws["G15"], ws["H15"] = h15[m]
        ws["G33"], ws["H33"] = "Summa fasta", ("=SUM(H2:H32)" if legacy_h33 else "=SUM(H2:H13)+SUM(H16:H32)")
        for i, (lab, amt, sym) in enumerate(SUBS_ROWS):
            ws[f"K{2 + i}"], ws[f"L{2 + i}"] = lab, amt
            if sym:
                ws[f"J{2 + i}"] = sym
        ws["K31"], ws["L31"] = "Summa abonnemang", "=SUM(L2:L30)"
        ws["N2"], ws["O2"] = "Billån", 20000 - 800 * (m - 1)
        for i, (lab, amt) in enumerate(AUTOGIRO):
            ws[f"N{20 + i}"], ws[f"O{20 + i}"] = lab, amt
        ws["N31"], ws["O31"] = "Summa autogiro", "=SUM(O20:O30)"
        ws["B18"], ws["C18"] = "Totalt räkningar", "=H33+L31+O31"
        ws["B19"], ws["C19"] = "Kvar efter räkningar", "=C15-C18"
        ws["B20"], ws["C20"] = "Levnadsbudget", 10000
        ws["B21"], ws["C21"] = "Disponibelt", "=C19-C22-C23"
        ws["B22"], ws["C22"] = "Transport", 2000
        ws["B23"], ws["C23"] = "Skattereserv", 500
        ws["B24"], ws["C24"] = "Extra sparande", "=C21-C20"
        ws["B26"], ws["C26"] = "Delsumma", "=H33+L31"
        ws["B27"], ws["C27"] = "Delsumma", "=O31"
        ws["B29"], ws["C29"] = "Totalsumma", "=H33+L31+O31"
        if m in outside:
            cell, lab, amt = outside[m]
            col = cell[0]
            ws[f"{chr(ord(col) - 1)}{cell[1:]}"], ws[cell] = lab, amt
    ys = wb["ÅRS Ekonomi"]
    ys["B1"], ys["C1"] = "Månad", "Netto"
    for m in months:
        ys[f"B{m + 1}"], ys[f"C{m + 1}"] = MONTH_NAMES[m - 1], f"='{m}'!C15"
    first = min(months)
    ys["B15"], ys["C15"] = "Hyra hela året", f"='{first}'!H2*12"  # årsformel som bara refererar en månad
    wb["Underhållstöd"]["B2"], wb["Underhållstöd"]["C2"] = "Underhåll per barn", 1500
    wb["Unerhåll uträkning avdrag"]["B2"], wb["Unerhåll uträkning avdrag"]["C2"] = "Avdrag per dag", 40
    wb["Spar1"]["B2"], wb["Spar1"]["C2"] = "Sparmål", 25000
    wb["Blad1"]["A1"] = "Mall – fyll i"
    wb["Blad2"]["A1"], wb["Blad2"]["B1"] = "Hjälpsumma", 999
    wb["ÄNDRA!!"]["A1"] = "Fiktiv testbok"
    return save_with_cache(wb, skip=set(no_cache))


class ExcelBase(DbTestCase):
    year = 2025

    def preview(self, data, year=None, mapping=None):
        return xlsx_import.analyze(data, year or self.year, mapping, "fiktiv.xlsx", self.conn)

    def commit(self, p, **kw):
        with db.tx(self.conn):
            return xlsx_import.commit(self.conn, p, **kw)

    def flags(self, p, ftype, sheet=None):
        return [f for f in p["flags"] if f["type"] == ftype and (sheet is None or f["sheet"] == sheet)]


class KravExcelImportTest(ExcelBase):
    def test_referensstruktur_19_blad(self):
        wb = openpyxl.load_workbook(io.BytesIO(make_workbook()))
        self.assertEqual(len(wb.sheetnames), 19)
        p = self.preview(make_workbook())
        self.assertEqual(len(p["months"]), 12)
        self.assertEqual(sorted(s["name"] for s in p["supplementary"]), sorted(SUPPLEMENTARY))
        self.assertFalse([w for w in p["warnings"] if "saknas" in w])

    def test_acceptansvarden_och_kontrollceller(self):
        p = self.preview(make_workbook())
        m1 = p["months"][0]
        self.assertEqual(m1["fields"], {"gross": kr(40000), "living": kr(10000), "transport": kr(2000),
                                        "tax": kr(500)})
        self.assertEqual(m1["field_refs"]["tax"], "C23")
        comp = {c["ref"]: c for c in m1["comparison"]}
        self.assertEqual(comp["C15"]["legacy"], kr(32000))
        self.assertEqual(comp["C18"]["legacy"], kr(15000))
        self.assertEqual(comp["C29"]["legacy"], comp["C18"]["legacy"])
        for ref, val in (("C15", 32000), ("C18", 15000), ("C29", 15000), ("C19", 17000), ("C21", 14500),
                         ("C24", 4500), ("H33", 12000), ("L31", 600), ("O31", 2400)):
            self.assertEqual(comp[ref]["proposal"], kr(val), ref)
            self.assertFalse(comp[ref]["diff"], ref)
        self.assertIsNone(comp["C26"]["proposal"])
        self.assertIsNone(comp["C27"]["proposal"])

    def test_kontrollceller_och_delsummor_blir_aldrig_poster(self):
        b, _ = self.commit(self.preview(make_workbook()))
        refs = {r[0].split("!")[1] for r in self.conn.execute("SELECT source_ref FROM items")}
        for ctl in ("C15", "C18", "C19", "C21", "C24", "C26", "C27", "C29", "H33", "L31", "O31"):
            self.assertNotIn(ctl, refs)
        s = self.summary(2025, 1)
        self.assertEqual((s["income_total"], s["bills_total"], s["left"], s["disposable"], s["extra"]),
                         (kr(32000), kr(15000), kr(17000), kr(14500), kr(4500)))
        self.assertEqual(s["savings_part"], kr(1000), "autogiro med sparande blir sparöverföring")
        # 2 inkomster + 9 fasta + 4 abonnemang + 3 autogiro + 2 avsättningar
        self.assertEqual(len(self.items(2025, 1)), 20)

    def test_mallar_hjalpkalkyler_och_arssummor_importeras_inte(self):
        self.commit(self.preview(make_workbook()))
        sheets = {r[0].split("!")[0] for r in self.conn.execute("SELECT source_ref FROM items")}
        self.assertTrue(sheets <= set(MONTH_SHEETS), sheets)
        names = {r[0] for r in self.conn.execute("SELECT name FROM supplementary_sheets")}
        self.assertEqual(names, set(SUPPLEMENTARY), "kompletterande blad bevaras som underlag")
        labels = {r[0] for r in self.conn.execute("SELECT label FROM items")}
        for bad in ("Underhåll per barn", "Avdrag per dag", "Sparmål", "Hjälpsumma", "Hyra hela året"):
            self.assertNotIn(bad, labels)

    def test_c23_ar_avsattning_till_skattereserv(self):
        self.commit(self.preview(make_workbook()))
        tax_items = [i for i in self.items(2025, 1) if i["account_id"] == self.tax]
        self.assertEqual([(i["kind"], i["budget"], i["source_ref"]) for i in tax_items],
                         [("reserve_alloc", kr(500), "1!C23")])
        tr = [i for i in self.items(2025, 1) if i["account_id"] == self.transport]
        self.assertEqual([(i["kind"], i["budget"]) for i in tr], [("reserve_alloc", kr(2000))])

    def test_h14_med_skatteetikett_blir_betalning_ur_reserv(self):
        p = self.preview(make_workbook(h14={3: ("Fordonsskatt", 1500)}))
        f = self.flags(p, "review", "3")
        self.assertEqual([x["ref"] for x in f], ["H14"])
        self.assertEqual(f[0]["default"], "reserve_payment")
        comp3 = {c["ref"]: c for c in p["months"][2]["comparison"]}
        self.assertEqual(comp3["C21"]["legacy"], kr(13000), "äldre kalkyl dubbelbelastar")
        self.assertEqual(comp3["C21"]["proposal"], kr(14500))
        self.assertTrue(comp3["C21"]["note"])
        self.commit(p)
        self.set_opening(self.tax, 0, 2025, 1)
        disp = [self.summary(2025, m)["disposable"] for m in (1, 2, 3)]
        self.assertEqual(disp, [kr(14500)] * 3)
        rows = calc.account_ledger(self.conn, self.tax)["rows"]
        self.assertEqual([r["closing"] for r in rows[:3]], [kr(500), kr(1000), 0])
        self.assertEqual(calc.year_summary(self.conn, 2025)["tax_paid"], kr(1500))

    def test_h14_utan_bekraftande_etikett_ar_inte_skatt(self):
        p = self.preview(make_workbook(h14={4: ("Övrig utgift", 300)}))
        f = self.flags(p, "review", "4")
        self.assertEqual(len(f), 1)
        self.assertNotEqual(f[0]["default"], "reserve_payment")

    def test_h15_granskas_separat(self):
        p = self.preview(make_workbook(h15={2: ("Kreditkortsfaktura", 900)}))
        f = self.flags(p, "review", "2")
        self.assertEqual([(x["ref"], x["default"]) for x in f], [("H15", "card_invoice")])
        self.commit(p)
        s = self.summary(2025, 2)
        self.assertEqual(s["disposable"], kr(14500))
        self.assertEqual(s["cashflow"]["card_invoices"], kr(900))

    def test_anvandarens_val_respekteras(self):
        p = self.preview(make_workbook(h14={3: ("Fordonsskatt", 1500)}))
        fid = self.flags(p, "review", "3")[0]["id"]
        self.commit(p, decisions={fid: "bill"})
        self.assertEqual(self.summary(2025, 3)["disposable"], kr(13000))

    def test_symboler_i_f_och_j_bevaras_otolkade(self):
        self.commit(self.preview(make_workbook()))
        marks = {i["label"]: i["marker"] for i in self.items(2025, 1) if i["marker"]}
        self.assertEqual(marks, {"Hyra": "✓", "Hemförsäkring": "*", "Film": "!"})
        hyra = next(i for i in self.items(2025, 1) if i["label"] == "Hyra")
        self.assertEqual((hyra["kind"], hyra["paid"]), ("bill", 0), "✓ får inte tolkas som betald")

    def test_belopp_utanfor_summor_flaggas_och_ignoreras_som_standard(self):
        p = self.preview(make_workbook(outside={5: ("H34", "Glasögon", 250)}))
        f = self.flags(p, "outside_sum", "5")
        self.assertEqual([x["ref"] for x in f], ["H34"])
        self.assertEqual(f[0]["default"], "ignore")
        self.commit(p)
        self.assertEqual(self.summary(2025, 5)["bills_total"], kr(15000))

    def test_arsformel_som_bara_refererar_en_manad_flaggas(self):
        p = self.preview(make_workbook())
        f = self.flags(p, "year_single_month")
        self.assertEqual([x["ref"] for x in f], ["C15"], "månadsrader ska inte flaggas, endast årsraden")

    def test_formel_utan_sparat_resultat(self):
        p = self.preview(make_workbook(no_cache=[("7", "C15")]))
        f = [x for x in self.flags(p, "formula_no_cache", "7") if x["ref"] == "C15"]
        self.assertEqual(len(f), 1)
        comp7 = {c["ref"]: c for c in p["months"][6]["comparison"]}
        self.assertTrue(comp7["C15"]["computed"])
        self.assertEqual(comp7["C15"]["legacy"], kr(32000), "säkert beräknat värde")

    def test_tomt_varde_och_nolla(self):
        p = self.preview(make_workbook(empty_fixed={8: "Tandläkare"}))
        f = self.flags(p, "empty_value", "8")
        self.assertEqual(len(f), 1)
        self.commit(p, decisions={f[0]["id"]: "zero"})
        it = [i for i in self.items(2025, 8) if i["label"] == "Tandläkare"]
        self.assertEqual([i["budget"] for i in it], [0])

    def test_tva_rader_med_samma_etikett_tappas_inte(self):
        p = self.preview(make_workbook(extra_fixed=[("Hemförsäkring", 200)], legacy_h33=False))
        self.commit(p)
        self.assertEqual(self.summary(2025, 1)["bills"]["fixed"], kr(12200))

    def test_samma_fil_tva_ganger_ger_inga_dubbletter(self):
        data = make_workbook()
        self.commit(self.preview(data))
        n = self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        p2 = self.preview(data)
        self.assertTrue(p2["duplicate_file"])
        _, s2 = self.commit(p2)
        self.assertEqual(s2["items"], 0)
        _, s3 = self.commit(self.preview(data), strategies={str(m): "merge" for m in range(1, 13)})
        self.assertEqual(s3["items"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], n)

    def test_trasig_fil_avvisas_utan_skrivning(self):
        bad = [b"", b"inte en xlsx", b"PK\x03\x04skrap", make_workbook()[:400]]
        buf = io.BytesIO()
        wb = openpyxl.Workbook()
        wb.active.title = "Annat"
        wb.save(buf)
        bad.append(buf.getvalue())
        for data in bad:
            with self.assertRaises(xlsx_import.ImportFailure):
                xlsx_import.analyze(data, 2025, None, "trasig.xlsx", self.conn)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], 0)

    def test_import_ar_en_transaktion(self):
        p = self.preview(make_workbook())
        p["months"][5]["month"] = 13  # ogiltig månad mitt i importen
        with self.assertRaises(Exception):
            self.commit(p)
        for t in ("import_batches", "months", "items", "debts", "debt_balances", "supplementary_sheets"):
            self.assertEqual(self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0], 0, t)

    def test_originalfilen_andras_aldrig(self):
        path = os.path.join(self.tmp, "original.xlsx")
        with open(path, "wb") as f:
            f.write(make_workbook())
        with open(path, "rb") as f:
            data = f.read()
        h = hashlib.sha256(data).hexdigest()
        mtime = os.stat(path).st_mtime_ns
        self.commit(self.preview(data))
        with open(path, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), h)
        self.assertEqual(os.stat(path).st_mtime_ns, mtime)

    def try_undo(self, batch):
        """Ångra en import. Returnerar False om appen vägrar för att skydda senare ändringar
        (godtagbart enligt KRAV så länge inget har skrivits)."""
        try:
            with db.tx(self.conn):
                xlsx_import.undo(self.conn, batch)
            return True
        except xlsx_import.ImportFailure:
            return False

    def test_angra_utan_senare_andringar_tar_bort_allt(self):
        b, _ = self.commit(self.preview(make_workbook()))
        self.assertTrue(self.try_undo(b))
        for t in ("months", "items", "debts", "debt_balances", "supplementary_sheets"):
            self.assertEqual(self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0], 0, t)
        self.assertEqual(self.conn.execute("SELECT undone FROM import_batches WHERE id=?", (b,)).fetchone()[0], 1)

    def test_angra_behaller_senare_manuella_poster(self):
        b, _ = self.commit(self.preview(make_workbook()))
        self.add(2025, 2, "bill", "Manuell senare post", kr(321))
        dump = list(self.conn.iterdump())
        if self.try_undo(b):
            self.assertEqual([i["label"] for i in self.items(2025, 2)], ["Manuell senare post"])
            self.assertIsNone(calc.load_month(self.conn, 2025, 1)[0])
        else:
            self.assertEqual(list(self.conn.iterdump()), dump, "vägrad ångring får inte ändra något")

    def test_angra_forlorar_inte_senare_andringar_av_importerade_poster(self):
        b, _ = self.commit(self.preview(make_workbook()))
        hyra = next(i for i in self.items(2025, 1) if i["label"] == "Hyra")
        self.conn.execute("UPDATE items SET actual=?, paid=1 WHERE id=?", (kr(7100), hyra["id"]))
        self.try_undo(b)
        kept = self.conn.execute("SELECT actual, paid FROM items WHERE id=?", (hyra["id"],)).fetchone()
        self.assertIsNotNone(kept, "senare ändrad post ska bevaras, eller ångra ska vägras")
        self.assertEqual((kept["actual"], kept["paid"]), (kr(7100), 1))


class KravExcelExportTest(ExcelBase):
    METRICS = ("income_total", "bills_total", "left", "allocs_total", "disposable", "extra",
               "reserve_payments", "card_invoices", "savings_part")

    def roundtrip(self, src_year=2025, dst_year=2030, mutate=None):
        data = xlsx_export.build(self.conn, src_year)
        if mutate:
            wb = openpyxl.load_workbook(io.BytesIO(data))
            mutate(wb)
            data = save_with_cache(wb)  # som när Excel räknar om och sparar
        p = xlsx_import.analyze(data, dst_year, None, "export.xlsx", self.conn)
        self.commit(p)
        return p, data

    def test_export_ar_riktig_xlsx_och_aterimport_ger_samma_summor(self):
        self.commit(self.preview(make_workbook(h14={3: ("Fordonsskatt", 1500)},
                                               h15={6: ("Kreditkortsfaktura", 900)})))
        before = [self.summary(2025, m) for m in range(1, 13)]
        data = xlsx_export.build(self.conn, 2025)
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        self.assertEqual(wb.sheetnames, SHEET_ORDER)
        self.assertEqual(wb["1"]["C21"].value, 14500)
        self.assertEqual(wb["3"]["C21"].value, 14500, "H14 ur reserv ingår inte i H33 i exporten")
        self.assertEqual(wb["1"]["C23"].value, 500)
        p, _ = self.roundtrip()
        self.assertFalse(self.flags(p, "outside_sum"))
        self.assertFalse(self.flags(p, "formula_no_cache"))
        after = [self.summary(2030, m) for m in range(1, 13)]
        for k in self.METRICS:
            self.assertEqual([s[k] for s in before], [s[k] for s in after], k)

    def test_anvandarandrad_cell_respekteras_vid_aterimport(self):
        self.commit(self.preview(make_workbook()))

        def edit(wb):
            ws = wb["1"]
            row = next(r for r in range(2, 34) if ws[f"G{r}"].value == "Hyra")
            ws[f"H{row}"] = 7500
        self.roundtrip(mutate=edit)
        self.assertEqual(self.summary(2030, 1)["bills"]["fixed"], kr(12500))
        self.assertEqual(self.summary(2030, 2)["bills"]["fixed"], kr(12000))

    def test_anvandaroverskriven_kontrollcell_varnas(self):
        self.commit(self.preview(make_workbook()))

        def edit(wb):
            wb["1"]["C21"] = 99999  # formel ersatt med siffra
        p, _ = self.roundtrip(mutate=edit)
        comp = {c["ref"]: c for c in p["months"][0]["comparison"]}
        self.assertEqual(comp["C21"]["legacy"], kr(99999))
        self.assertEqual(comp["C21"]["proposal"], kr(14500), "appens beräkning används, inte cellen")
        self.assertTrue(comp["C21"]["diff"] and comp["C21"]["note"], "avvikelsen ska visas")
        self.assertEqual(self.summary(2030, 1)["disposable"], kr(14500))

    def test_aterimport_behaller_sparande(self):
        self.add(2025, 1, "net_salary", "Lön", kr(20000))
        self.add(2025, 1, "savings_transfer", "Semesterkassa", kr(1000))
        self.roundtrip()
        self.assertEqual(self.summary(2030, 1)["savings_part"], kr(1000))

    def test_aterimport_behaller_lanebetalning(self):
        did = self.conn.execute("INSERT INTO debts(name) VALUES('Fiktivt lån')").lastrowid
        self.add(2025, 1, "debt_payment", "Fiktivt lån", kr(1000), debt_id=did, amort=kr(800), interest=kr(200))
        self.roundtrip()
        self.assertEqual(self.summary(2030, 1)["debt_part"], kr(1000))

    def test_aterimport_behaller_reservfordelning(self):
        other = self.conn.execute("INSERT INTO accounts(name, kind, purpose, opening) "
                                  "VALUES('Semesterreserv','reserve','other',0)").lastrowid
        self.add(2025, 1, "net_salary", "Lön", kr(20000))
        self.add(2025, 1, "reserve_alloc", "Transport", kr(2000), account_id=self.transport)
        self.add(2025, 1, "reserve_alloc", "Semester", kr(300), account_id=other)
        before = self.summary(2025, 1)["allocs"]
        self.roundtrip()
        self.assertEqual(self.summary(2030, 1)["allocs"], before)

    def test_export_andrar_inte_databasen(self):
        self.commit(self.preview(make_workbook()))
        dump = list(self.conn.iterdump())
        xlsx_export.build(self.conn, 2025)
        self.assertEqual(list(self.conn.iterdump()), dump)


if __name__ == "__main__":
    unittest.main()
