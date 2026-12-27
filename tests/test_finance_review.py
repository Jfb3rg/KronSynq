"""Regressionsprov för ekonomifynden i granskningen av 0.3.1-dev. Alla uppgifter är fiktiva."""
import datetime as dt
import json
import unittest

from app import calc, db, notify, planning, subs
from tests.helpers import ServerMixin, TempDataMixin, kr

D = dt.date


class FinanceCase(TempDataMixin, unittest.TestCase):
    def add(self, y, m, kind, label, budget, **kw):
        mid, _ = db.get_or_create_month(self.conn, y, m)
        row = {"month_id": mid, "kind": kind, "label": label, "budget": budget,
               "series_key": db.new_series(), **kw}
        return self.conn.execute(
            f"INSERT INTO items({','.join(row)}) VALUES({','.join('?' for _ in row)})", list(row.values())).lastrowid

    def items(self, y, m):
        return calc.load_month(self.conn, y, m)[1]

    def copy(self, src, dst, mode="full", **kw):
        plan = planning.preview(self.conn, src, dst, mode, **kw)
        with db.tx(self.conn):
            planning.apply(self.conn, plan)
        return plan


class DebtOutcomeTest(FinanceCase):
    """Punkt 4: skuldsaldot följer utfallet, inte bara planen."""

    def setUp(self):
        super().setUp()
        self.debt = self.conn.execute(
            "INSERT INTO debts(name,opening,opening_year,opening_month) VALUES('Fiktivt lån',?,2031,1)",
            (kr(20000),)).lastrowid

    def pay(self, month, budget=1000, amort=800, interest=200, **kw):
        split = {k: None if v is None else kr(v) for k, v in (("amort", amort), ("interest", interest))}
        return self.add(2031, month, "debt_payment", "Fiktivt lån", kr(budget), debt_id=self.debt, **split, **kw)

    def row(self, month=1):
        return next(r for r in calc.debt_ledger(self.conn, self.debt)["rows"] if r["month"] == month)

    def test_prognos_utan_utfall_foljer_planen(self):
        self.pay(1)
        row = self.row()
        self.assertEqual((row["closing"], row["amort"], row["interest"]), (kr(19200), kr(800), kr(200)))
        self.assertIs(row["split_mismatch"], False)

    def test_utfall_enligt_plan(self):
        self.pay(1, actual=kr(1000), paid=1)
        self.assertEqual((self.row()["closing"], self.row()["split_mismatch"]), (kr(19200), False))

    def test_nollutfall_ger_ingen_amortering(self):
        for paid in (0, 1):
            with self.subTest(paid=paid):
                self.conn.execute("DELETE FROM items")
                self.pay(1, actual=0, paid=paid)
                row = self.row()
                self.assertEqual((row["closing"], row["amort"], row["interest"], row["paid"]), (kr(20000), 0, 0, 0))
                self.assertIs(row["split_mismatch"], False)

    def test_nollutfall_utan_fordelning(self):
        self.pay(1, amort=None, interest=None, actual=0)
        self.assertEqual((self.row()["closing"], self.row()["split_mismatch"]), (kr(20000), False))

    def test_avvikande_utfall_ger_okant_saldo_tills_avlasning(self):
        self.pay(1, actual=kr(5000), paid=1)
        self.pay(2)
        self.pay(3)
        self.pay(4)
        self.conn.execute("INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(?,2031,3,?)",
                          (self.debt, kr(14000)))
        ledger = calc.debt_ledger(self.conn, self.debt)
        self.assertEqual([r["closing"] for r in ledger["rows"]], [None, None, kr(14000), kr(13200)])
        self.assertEqual([r["split_mismatch"] for r in ledger["rows"]], [True, False, False, False])
        first = ledger["rows"][0]
        self.assertEqual((first["paid"], first["amort"], first["interest"]), (kr(5000), None, None))
        self.assertEqual(ledger["balance"], kr(13200))

    def test_avlast_saldo_galler_samma_manad(self):
        self.pay(1, actual=kr(5000))
        self.conn.execute("INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(?,2031,1,?)",
                          (self.debt, kr(15100)))
        row = self.row()
        self.assertEqual((row["closing"], row["source"], row["split_mismatch"]), (kr(15100), "avläst", True))

    def test_utfall_utan_fordelning(self):
        self.pay(1, amort=None, interest=None, actual=kr(900))
        self.assertEqual((self.row()["closing"], self.row()["split_mismatch"]), (None, True))

    def test_ratad_fordelning_ger_saldo_igen(self):
        self.pay(1, budget=5000, amort=4800, interest=200, actual=kr(5000))
        self.assertEqual((self.row()["closing"], self.row()["split_mismatch"]), (kr(15200), False))

    def test_gammal_fordelning_efter_budgetandring(self):
        iid = self.pay(1, budget=3000)
        self.assertEqual(self.row()["closing"], kr(19200), "prognosen ligger kvar innan betalning")
        self.conn.execute("UPDATE items SET paid=1 WHERE id=?", (iid,))
        self.assertEqual((self.row()["closing"], self.row()["split_mismatch"]), (None, True))

    def test_flera_betalningar_samma_manad(self):
        self.pay(1)
        self.pay(1, actual=0)
        self.assertEqual(self.row()["closing"], kr(19200))
        self.pay(1, actual=kr(1))
        self.assertEqual((self.row()["closing"], self.row()["split_mismatch"]), (None, True))

    def test_arsvyn_visar_okant(self):
        self.pay(1, actual=kr(5000))
        self.assertIsNone(calc.year_summary(self.conn, 2031)["balances"]["debts"][0]["balance"])


class YearStartTest(FinanceCase):
    """Punkt 10: inget saldo före ingångsmånaden."""

    def setUp(self):
        super().setUp()
        self.conn.execute("INSERT INTO debts(name,opening,opening_year,opening_month) VALUES('Lån',?,2032,1)", (kr(20000),))
        self.acc = self.conn.execute(
            "INSERT INTO accounts(name,kind,opening,opening_year,opening_month) VALUES('Buffert','savings',?,2032,1)",
            (kr(9000),)).lastrowid

    def balances(self, year):
        b = calc.year_summary(self.conn, year)["balances"]
        return {x["name"]: x["balance"] for x in b["debts"] + b["accounts"] if x["name"] in ("Lån", "Buffert")}

    def test_inget_framtida_saldo_i_aldre_ar(self):
        db.get_or_create_month(self.conn, 2031, 12)
        self.assertEqual(self.balances(2031), {})

    def test_saldo_fran_ingangsaret_och_framat_utan_rorelser(self):
        for year in (2032, 2033):
            self.assertEqual(self.balances(year), {"Lån": kr(20000), "Buffert": kr(9000)}, year)

    def test_start_senare_under_aret(self):
        self.conn.execute("UPDATE accounts SET opening_month=6 WHERE id=?", (self.acc,))
        self.conn.execute("UPDATE debts SET opening_month=6")
        db.get_or_create_month(self.conn, 2032, 3)
        self.assertEqual(self.balances(2032), {"Lån": kr(20000), "Buffert": kr(9000)})

    def test_senaste_kanda_saldo_foljer_med(self):
        self.add(2032, 2, "savings_transfer", "Sparande", kr(500), account_id=self.acc)
        self.assertEqual(self.balances(2033)["Buffert"], kr(9500))
        self.assertEqual(self.balances(2031), {})

    def test_kontohistorik_fore_start_ar_okand(self):
        self.assertIsNone(calc.account_ledger(self.conn, self.acc, (2031, 12))["balance"])
        self.assertEqual(calc.account_ledger(self.conn, self.acc, (2032, 1))["balance"], kr(9000))

    def test_konto_utan_startdatum_visas(self):
        self.conn.execute("UPDATE accounts SET opening_year=NULL,opening_month=NULL WHERE id=?", (self.acc,))
        self.assertEqual(self.balances(2031), {"Buffert": kr(9000)})


class CalculatorTest(unittest.TestCase):
    """Punkt 15: positiv period och inget negativt antal dagar."""

    def cost(self, **row):
        return calc.calc_preview("fordon", {"rows": [{"label": "Skatt", "amount": "1200", **row}]})["total"]

    def support(self, days):
        return calc.calc_preview("underhall", {"persons": [
            {"name": "Barn A", "monthly": "1500", "days": days, "deduction_per_day": "40"}]})["total"]

    def test_ogiltig_period(self):
        for value in (0, "0", -1, "-1", "-0,5", "nan", "inf"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.cost(per_months=value)

    def test_giltig_period(self):
        self.assertEqual(self.cost(per_months=12), kr(100))
        self.assertEqual(self.cost(per_months="0,5"), kr(2400))
        for blank in ({}, {"per_months": ""}, {"per_months": None}):
            self.assertEqual(self.cost(**blank), kr(1200))

    def test_dagar(self):
        for value in (-5, "-5", "-0,1", "nan"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.support(value)
        self.assertEqual([self.support(v) for v in (0, "", 6)], [kr(1500), kr(1500), kr(1260)])


class CalculatorApiTest(ServerMixin, unittest.TestCase):
    def test_sparad_kalkyl_med_noll_manader_kan_inte_bokforas(self):
        self.c.setup()
        cid = self.conn.execute("INSERT INTO calcs(type,name,params) VALUES(?,?,?)",
                                ("fordon", "Prov", json.dumps({"rows": [{"amount": "100", "per_months": 0}]}))).lastrowid
        self.c.req("GET", "/api/calcs")
        status, data, _ = self.c.req("POST", f"/api/calcs/{cid}/book", {"year":2031, "month":1})
        self.assertEqual(status, 400, data)
        self.assertIn("månader", data["error"])
        self.assertIsNone(calc.load_month(self.conn, 2031, 1)[0])

    def test_nekas_fore_forhandsgranskning_och_sparande(self):
        self.c.setup()
        body = {"type": "fordon", "name": "Bil", "params": {"rows": [{"amount": "100", "per_months": 0}]}}
        for path in ("/api/calcs/preview", "/api/calcs"):
            status, data, _ = self.c.req("POST", path, body)
            self.assertEqual(status, 400, data)
        self.assertEqual(self.c.req("GET", "/api/calcs")[1]["calcs"], [])


class CardInvoiceCopyTest(FinanceCase):
    """Punkt 7: uttryckligen återkommande kortfaktura följer med."""

    def setUp(self):
        super().setUp()
        self.add(2031, 1, "net_salary", "Lön", kr(30000))
        self.add(2031, 1, "card_invoice", "Kortfaktura", kr(1000), actual=kr(1234), paid=1, recurring=1)

    def test_kopieras_utan_utfall_och_utan_dubblett(self):
        for mode in ("full", "recurring"):
            with self.subTest(mode=mode):
                self.copy((2031, 1), (2031, 2), mode)
                rows = [i for i in self.items(2031, 2) if i["kind"] == "card_invoice"]
                self.assertEqual([(i["budget"], i["actual"], i["paid"], i["recurring"]) for i in rows],
                                 [(kr(1000), None, 0, 1)])
        self.assertEqual(self.items(2031, 1)[1]["actual"], kr(1234), "källmånaden är oförändrad")

    def test_engangsfaktura_uttag_och_kop_kopieras_inte(self):
        tax = db.reserve_id(self.conn, "tax")
        single = self.add(2031, 1, "card_invoice", "Enstaka faktura", kr(700), recurring=0)
        payment = self.add(2031, 1, "reserve_payment", "Fordonsskatt", kr(1500), account_id=tax, recurring=1)
        purchase = self.add(2031, 1, "bill", "Köp", kr(400), method="kreditkort", recurring=0, paid=1)
        for kwargs in ({"mode": "full", "once": True}, {"mode": "select", "selected": [single, payment, purchase]}):
            plan = planning.preview(self.conn, (2031, 1), (2031, 2), **kwargs)
            self.assertFalse({"Enstaka faktura", "Fordonsskatt", "Köp"} & {r["label"] for r in plan["rows"]})
            self.assertTrue(any("Enstaka faktura är en kortfaktura" in n for n in plan["notes"]))

    def test_prognos_raknar_fakturan_en_gang(self):
        self.add(2031, 1, "bill", "Prenumeration på kort", kr(300), method="kreditkort")
        months = planning.forecast(self.conn, 2031)
        self.assertEqual({m["cash"] for m in months[1:]}, {kr(29000)}, "köpet betalas via fakturan")
        self.assertEqual({m["bills"] for m in months}, {kr(300)}, "fakturan belastar inte budgeten")
        self.assertEqual(sum(m["cash"] for m in months), kr(12 * 29000 - 234))
        self.assertIsNone(calc.load_month(self.conn, 2031, 2)[0], "prognosen skriver inget")


class DueDateCopyTest(FinanceCase):
    """Punkt 8: avståndet mellan budgetmånad och förfallodatum behålls."""

    def due(self, y, m):
        return self.items(y, m)[0]["due_date"]

    def chain(self, start, due, *targets):
        self.add(*start, "bill", "Hyra", kr(8000), due_date=due)
        out = []
        for dst in targets:
            self.copy(start, dst)
            out.append(self.due(*dst))
            start = dst
        return out

    def test_forfaller_manaden_efter_over_arsskifte(self):
        self.assertEqual(self.chain((2031, 11), "2031-12-01", (2031, 12), (2032, 1), (2032, 2)),
                         ["2032-01-01", "2032-02-01", "2032-03-01"])

    def test_dag_31_med_forskjutning(self):
        self.assertEqual(self.chain((2031, 12), "2032-01-31", (2032, 1), (2032, 2), (2032, 3)),
                         ["2032-02-29", "2032-03-31", "2032-04-30"])

    def test_samma_manad_dag_31(self):
        self.assertEqual(self.chain((2031, 1), "2031-01-31", (2031, 2), (2031, 3)), ["2031-02-28", "2031-03-31"])

    def test_manaden_fore(self):
        self.assertEqual(self.chain((2032, 1), "2031-12-30", (2032, 2), (2032, 3)), ["2032-01-30", "2032-02-29"])

    def test_hoppa_over_en_manad(self):
        self.assertEqual(self.chain((2031, 1), "2031-02-01", (2031, 5)), ["2031-06-01"])

    def test_avlagset_datum_laggs_i_malmanaden_med_upplysning(self):
        self.add(2032, 1, "bill", "Hyra", kr(8000), due_date="2030-01-27")
        plan = self.copy((2032, 1), (2032, 2))
        self.assertEqual(self.due(2032, 2), "2032-02-27")
        self.assertTrue(any("Kontrollera det nya datumet 2032-02-27" in n for n in plan["notes"]))

    def test_forskjutning_syns_i_forhandsgranskningen(self):
        self.add(2031, 1, "bill", "Hyra", kr(8000), due_date="2031-02-01")
        plan = planning.preview(self.conn, (2031, 1), (2031, 2))
        self.assertIn("Hyra förfaller 2031-03-01, månaden efter budgetmånaden som i källan.", plan["notes"])


class CurrencyCopyTest(FinanceCase):
    """Punkt 22: valutaunderlaget följer med det kopierade kronbeloppet."""
    FX = {"amount": 4000, "currency": "EUR", "rate_micro": 10_000_000, "date": "2031-01-10", "source": "lokal"}

    def test_underlaget_behalls_och_kallan_ar_oforandrad(self):
        self.add(2031, 1, "bill", "Molntjänst", kr(400), budget_fx=json.dumps(self.FX), actual=kr(410),
                 actual_fx=json.dumps(dict(self.FX, rate_micro=10_250_000)), paid=1)
        before = calc.load_month(self.conn, 2031, 1)
        plan = self.copy((2031, 1), (2031, 2))
        row = self.items(2031, 2)[0]
        self.assertEqual((row["budget"], json.loads(row["budget_fx"])), (kr(400), self.FX))
        self.assertEqual((row["actual"], row["actual_fx"], row["paid"]), (None, None, 0))
        self.assertEqual(before, calc.load_month(self.conn, 2031, 1))
        note = next(n for n in plan["notes"] if n.startswith("Molntjänst"))
        self.assertIn("EUR", note)
        self.assertIn("2031-01-10", note)
        with db.tx(self.conn):
            planning.undo(self.conn, (2031, 2))
        self.assertIsNone(calc.load_month(self.conn, 2031, 2)[0])

    def test_inaktuellt_underlag_foljer_inte_med(self):
        for fx in (json.dumps(self.FX), "trasigt", "{}", "[]"):
            with self.subTest(fx=fx):
                self.conn.execute("DELETE FROM months")
                self.add(2031, 1, "bill", "Molntjänst", kr(500), budget_fx=fx)
                self.copy((2031, 1), (2031, 2))
                row = self.items(2031, 2)[0]
                self.assertEqual((row["budget"], row["budget_fx"]), (kr(500), None))


class RateBaseTest(unittest.TestCase):
    """Punkt 12: bara SEK som bas godtas."""

    def test_annan_bas_avvisas(self):
        for base in ("EUR", "USD", "sek", 1, ["SEK"]):
            with self.subTest(base=base), self.assertRaises(ValueError):
                subs.parse_auto_rates({"base": base, "date": "2031-01-10", "rates": {"SEK": 10.8, "USD": 1.08}})

    def test_sek_och_utelamnad_bas(self):
        self.assertEqual(subs.parse_auto_rates({"base": "SEK", "date": "2031-01-10", "rates": {"EUR": 0.1}}),
                         ("2031-01-10", {"EUR": 10_000_000}))
        for extra in ({}, {"base": ""}, {"base": None}):
            self.assertEqual(subs.parse_auto_rates({"rates": {"USD": 10.5}, **extra})[1], {"USD": 10_500_000})


class CancelDeadlineTest(FinanceCase):
    """Punkt 18: visa nästa uppsägningsdag som går att använda."""

    def sub(self, **kw):
        return {"cycle": "month", "start_date": "2030-01-20", "notice_days": 30, **kw}

    def test_passerad_frist_ger_nasta(self):
        self.assertEqual(subs.cancel_deadline(self.sub(), D(2031, 3, 1)), D(2031, 3, 21))

    def test_sista_dagen_galler_fortfarande(self):
        self.assertEqual(subs.cancel_deadline(self.sub(), D(2031, 3, 21)), D(2031, 3, 21))
        self.assertEqual(subs.cancel_deadline(self.sub(), D(2031, 3, 22)), D(2031, 4, 20))

    def test_ar_och_lang_uppsagningstid(self):
        self.assertEqual(subs.cancel_deadline(self.sub(cycle="year"), D(2031, 1, 1)), D(2031, 12, 21))
        self.assertEqual(subs.cancel_deadline(self.sub(cycle="year", notice_days=900), D(2031, 1, 1)), D(2031, 8, 4))

    def test_utan_uppsagningstid(self):
        self.assertEqual(subs.cancel_deadline(self.sub(notice_days=None), D(2031, 3, 20)), D(2031, 3, 20))

    def test_slutdatum_och_uppsagt(self):
        self.assertIsNone(subs.cancel_deadline(self.sub(end_date="2031-03-31"), D(2031, 3, 1)))
        self.assertIsNone(subs.cancel_deadline(self.sub(cancelled_on="2031-02-01"), D(2031, 3, 1)))

    def test_alltid_idag_eller_senare(self):
        for cycle in ("month", "quarter", "year"):
            for notice in (0, 14, 30, 90):
                sub = self.sub(cycle=cycle, start_date="2030-01-31", notice_days=notice)
                for n in range(0, 400, 7):
                    today = D(2031, 1, 1) + dt.timedelta(days=n)
                    deadline = subs.cancel_deadline(sub, today)
                    self.assertGreaterEqual(deadline, today)
                    renewal = deadline + dt.timedelta(days=notice)
                    self.assertEqual(subs.charge_dates(sub, renewal, renewal), [renewal])

    def test_avisering_for_nasta_anvandbara_dag(self):
        self.conn.execute("INSERT INTO subscriptions(name,cycle,start_date,notice_days) VALUES('Tidning','month','2030-01-20',30)")
        texts = [m["text"] for m in notify.upcoming(self.conn, D(2031, 3, 19), 3)]
        self.assertIn("Sista dag att säga upp Tidning: 2031-03-21", texts)


if __name__ == "__main__":
    unittest.main()
