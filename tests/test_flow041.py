"""Konton, lån, prognos, avsättningar och kalkyler i 0.4.1. Enbart fiktiva data."""
import unittest

from app import calc, db, money, planning
from tests.helpers import ServerMixin, TempDataMixin, kr
from tests.test_calc import add


def dump(conn):
    return [list(map(tuple, conn.execute(f"SELECT * FROM {table} ORDER BY 1")))
            for table in ("months", "items", "accounts", "debts", "debt_balances", "meta")]


class Payroll(TempDataMixin, unittest.TestCase):
    """Punkt 1. Lönekontot behåller sina flöden när saldot är okänt."""

    def setUp(self):
        super().setUp()
        self.buffer = self.conn.execute(
            "INSERT INTO accounts(name,kind,opening,opening_year,opening_month) "
            "VALUES('Provbuffert','bank',?,2031,1)", (kr(5000),)).lastrowid
        for month in (1, 2):
            add(self.conn, 2031, month, "net_salary", "Lön", kr(30000), paid=1)
            add(self.conn, 2031, month, "bill", "Hyra", kr(10000), paid=1)

    def start(self, year, month=1):
        self.conn.execute("UPDATE accounts SET opening=?,opening_year=?,opening_month=? WHERE id=1",
                          (kr(700), year, month))

    def test_buffer_is_same_before_and_after_new_opening(self):
        before = calc.account_ledger(self.conn, self.buffer, calendar_year=2031)
        self.assertEqual((before["balance"], before["actual_balance"]), (kr(5000), kr(5000)))
        for start in ((2032, 1), (2032, 6), (2040, 1)):
            with self.subTest(start=start):
                self.start(*start)
                self.assertEqual(calc.account_ledger(self.conn, self.buffer, calendar_year=2031), before)

    def test_payroll_shows_flow_with_unknown_balance(self):
        self.start(2032)
        ledger = calc.account_ledger(self.conn, 1, calendar_year=2031)
        self.assertIsNone(ledger["balance"])
        self.assertIsNone(ledger["actual_balance"])
        self.assertEqual([r["actual_net"] for r in ledger["rows"][:3]], [kr(20000), kr(20000), 0])
        add(self.conn, 2032, 1, "net_salary", "Lön", kr(300), paid=1)
        self.assertEqual(calc.account_ledger(self.conn, 1, (2032, 1))["actual_balance"], kr(1000))

    def test_transfer_to_buffer_is_still_counted(self):
        self.start(2032)
        add(self.conn, 2031, 2, "savings_transfer", "Buffert", kr(400), account_id=self.buffer, paid=1)
        self.assertEqual(calc.account_ledger(self.conn, self.buffer, (2031, 12))["actual_balance"], kr(5400))


class Loans(ServerMixin, unittest.TestCase):
    """Punkt 2. Betalningen upphör när lånet är slut."""

    def setUp(self):
        super().setUp()
        self.c.setup()
        self.debt = self.loan(1000)

    def loan(self, opening, name="Provlån"):
        return self.conn.execute("INSERT INTO debts(name,opening,opening_year,opening_month) VALUES(?,?,2030,12)",
                                 (name, None if opening is None else kr(opening))).lastrowid

    def pay(self, y, m, amort=1000, interest=10, budget=None, debt=None, label="Provlån", **kw):
        split = {k: None if v is None else kr(v) for k, v in (("amort", amort), ("interest", interest))}
        budget = (amort or 0) + (interest or 0) if budget is None else budget
        return add(self.conn, y, m, "debt_payment", label, kr(budget), debt_id=debt or self.debt, **split, **kw)

    def balance(self, y, m, debt=None):
        return calc.debt_ledger(self.conn, debt or self.debt, (y, m))["balance"]

    def copy(self, src, dst, **kw):
        plan = planning.preview(self.conn, src, dst, **kw)
        planning.apply(self.conn, plan)
        return plan

    def test_gaps_before_year_are_counted_once(self):
        self.conn.execute("UPDATE debts SET opening=?,opening_year=2031,opening_month=1", (kr(5000),))
        self.pay(2031, 3)
        before = dump(self.conn)
        self.assertEqual(sum(r["bills"] for r in planning.forecast(self.conn, 2031)), kr(5050))
        for year in (2032, 2033):
            self.assertEqual(sum(r["bills"] for r in planning.forecast(self.conn, year)), 0)
        annual, _ = planning.preview_year(self.conn, (2031, 3))
        self.assertEqual(sum(r["bills"] for r in annual["months"]), 0)
        self.assertIn("luckor", " ".join(annual["warnings"]))
        jan = planning.preview(self.conn, (2031, 3), (2032, 1))
        self.assertEqual(jan["rows"], [])
        self.assertIn("luckor", " ".join(jan["notes"]))
        self.assertEqual(dump(self.conn), before)

    def test_gaps_stop_at_a_new_debt_reading(self):
        self.conn.execute("UPDATE debts SET opening=?", (kr(12000),))
        self.pay(2031, 3)
        self.conn.execute("INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(?,2031,11,?)",
                          (self.debt, kr(1800)))
        self.assertEqual([r["bills"] for r in planning.forecast(self.conn, 2032)], [kr(810)] + [0] * 11)

    def test_forecast_pays_once(self):
        self.pay(2031, 1)
        before = dump(self.conn)
        rows = planning.forecast(self.conn, 2031)
        self.assertEqual([r["bills"] for r in rows], [kr(1010)] + [0] * 11)
        self.assertEqual(dump(self.conn), before)

    def test_forecast_without_saved_payment_in_year(self):
        self.conn.execute("UPDATE debts SET opening=?", (kr(2300),))
        self.pay(2030, 12)  # 1 300 kr återstår vid årsskiftet.
        rows = planning.forecast(self.conn, 2031)
        self.assertEqual([r["bills"] for r in rows], [kr(1010), kr(310)] + [0] * 10)
        self.assertEqual(rows[0]["warnings"], [])
        self.assertIn(f"slutbetalas i februari 2031 med {money.fmt(kr(310))}", " ".join(rows[1]["warnings"]))

    def test_monthly_copy_never_goes_below_zero(self):
        self.conn.execute("UPDATE debts SET opening=?", (kr(1300),))
        self.pay(2031, 1)
        feb = self.copy((2031, 1), (2031, 2))
        self.assertEqual([(r["budget"], r["amort"], r["interest"]) for r in feb["rows"]],
                         [(kr(310), kr(300), kr(10))])
        self.assertEqual(feb["loans"][0]["state"], "final")
        self.assertEqual(self.balance(2031, 2), 0)
        march = self.copy((2031, 2), (2031, 3))
        self.assertEqual(march["rows"], [])
        self.assertIn("slutbetalt", " ".join(march["notes"]))
        self.assertEqual(self.balance(2031, 3), 0)

    def test_year_copy_carries_balance_between_months(self):
        self.conn.execute("UPDATE debts SET opening=?", (kr(3600),))
        self.pay(2030, 12)
        # En sparad betalning i mars räknas även när januari och februari ännu är förslag.
        self.pay(2031, 3, amort=600, interest=0)
        path = "/api/month/2030/12/copy-year/"
        code, plan, _ = self.c.req("POST", path + "preview", {})
        self.assertEqual(code, 200, plan)
        self.assertEqual([m.get("bills") for m in plan["months"]], [kr(1010), kr(1010), None] + [0] * 9)
        code, done, _ = self.c.req("POST", path + "apply", {"revision": plan["revision"]})
        self.assertEqual(code, 200, done)
        self.assertEqual(self.balance(2031, 2), kr(600))
        self.assertEqual(self.balance(2031, 12), 0)

    def test_year_copy_shows_final_payment(self):
        self.conn.execute("UPDATE debts SET opening=?", (kr(2700),))
        self.pay(2030, 12)
        plan, _ = planning.preview_year(self.conn, (2030, 12))
        self.assertEqual([m["bills"] for m in plan["months"]], [kr(1010), kr(710)] + [0] * 10)
        self.assertEqual(len(plan["warnings"]), 1)
        self.assertIn("slutbetalas i februari 2031", plan["warnings"][0])

    def test_unknown_balance_or_split_is_kept_and_flagged(self):
        unknown = self.loan(None, "Okänt saldo")
        for name, args in (("saldo", dict(debt=unknown)),
                           ("fördelning", dict(amort=None, interest=None, budget=500)),
                           ("avvikande", dict(amort=100, interest=10, budget=500))):
            with self.subTest(name):
                self.conn.execute("DELETE FROM months")
                self.pay(2031, 1, **args)
                source = calc.load_month(self.conn, 2031, 1)[1][0]
                plan = planning.preview(self.conn, (2031, 1), (2031, 2))
                self.assertEqual([r["budget"] for r in plan["rows"]], [source["budget"]])
                self.assertEqual([x["state"] for x in plan["loans"]], ["unknown"])
                self.assertIn("okänd", " ".join(plan["notes"]))
                rows = planning.forecast(self.conn, 2031)
                self.assertEqual(rows[1]["bills"], source["budget"])
                self.assertEqual(len({w for r in rows for w in r["warnings"]}), 1)

    def test_read_balance_wins_and_same_month_reading_is_closing(self):
        self.conn.execute("UPDATE debts SET opening=?", (kr(9000),))
        self.pay(2031, 1)
        self.conn.execute("INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(?,2031,1,?)", (self.debt, kr(400)))
        plan = planning.preview(self.conn, (2031, 1), (2031, 2))
        self.assertEqual(plan["rows"][0]["budget"], kr(410))
        # Ett slutsaldo i målmånaden får inte dra bort betalningen som ledde dit.
        self.conn.execute("INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(?,2031,2,0)", (self.debt,))
        self.assertEqual(planning.preview(self.conn, (2031, 1), (2031, 2))["rows"][0]["budget"], kr(410))

    def test_two_payments_share_balance(self):
        self.conn.execute("UPDATE debts SET opening=?", (kr(2500),))
        self.pay(2031, 1, amort=800, interest=0)
        self.pay(2031, 1, amort=800, interest=0, label="Extra")
        plan = planning.preview(self.conn, (2031, 1), (2031, 2))
        self.assertEqual([r["budget"] for r in plan["rows"]], [kr(800), kr(100)])

    def test_interest_only_and_zero_payment_continue(self):
        self.pay(2031, 1, amort=0, interest=25)
        self.assertEqual([r["bills"] for r in planning.forecast(self.conn, 2031)], [kr(25)] * 12)


class ForecastBasis(ServerMixin, unittest.TestCase):
    """Punkt 3. En ensam rad i en framtida månad ersätter inte hela underlaget."""

    def setUp(self):
        super().setUp()
        self.c.setup()
        add(self.conn, 2031, 12, "net_salary", "Lön", kr(30000))
        add(self.conn, 2031, 12, "bill", "Hyra", kr(9000))
        add(self.conn, 2031, 12, "bill", "El", kr(1000))
        self.conn.execute("UPDATE months SET living_budget=?", (kr(6000),))

    def forecast(self):
        before = dump(self.conn)
        rows = planning.forecast(self.conn, 2032)
        self.assertEqual(dump(self.conn), before, "prognosen skriver inget")
        return rows

    def book(self, month=3):
        code, data, _ = self.c.req("POST", "/api/calcs", {"type": "fri", "name": "Provkalkyl",
                                   "params": {"rows": [{"label": "Prov", "amount": "250"}]}})
        self.assertEqual(code, 200, data)
        code, data, _ = self.c.req("POST", f"/api/calcs/{data['calcs'][0]['id']}/book", {"year": 2032, "month": month})
        self.assertEqual(code, 200, data)

    def test_booked_calculation_keeps_income(self):
        self.book()
        rows = self.forecast()
        self.assertEqual([r["income"] for r in rows], [kr(30000)] * 2 + [0] + [kr(30000)] * 9)
        self.assertEqual([r["bills"] for r in rows], [kr(10000)] * 2 + [kr(250)] + [kr(10250)] * 9)
        self.assertEqual(rows[3]["extra"], kr(30000 - 10250 - 6000))
        # Den sparade månaden visas med sina egna rader.
        saved = calc.month_summary(self.conn, 2032, 3)[2]
        self.assertEqual((rows[2]["income"], rows[2]["bills"], rows[2]["cash"]),
                         (saved["income_total"], saved["bills_total"], saved["cashflow"]["net"]))
        self.assertEqual([r["partial"] for r in rows], [False] * 2 + [True] + [False] * 9)
        self.assertEqual(rows[0]["basis"], dict(year=2031, month=12, partial=[]))
        self.assertIsNone(rows[2]["basis"])
        self.assertEqual(rows[3]["basis"], dict(year=2031, month=12, partial=[dict(year=2032, month=3)]))
        self.assertEqual((rows[0]["warnings"], rows[2]["warnings"]), ([], []))
        self.assertIn("Mars 2032 verkar delvis ifylld", rows[3]["warnings"][0])
        self.assertIn("december 2031", rows[3]["warnings"][0])

    def test_api_returns_basis(self):
        self.book()
        code, data, _ = self.c.req("GET", "/api/year/2032")
        self.assertEqual(code, 200, data)
        self.assertTrue(data["forecast"][2]["partial"])
        self.assertTrue(data["forecast"][3]["warnings"])

    def test_complete_month_replaces_basis(self):
        add(self.conn, 2032, 3, "net_salary", "Lön", kr(31000))
        add(self.conn, 2032, 3, "bill", "Ny hyra", kr(8000))
        add(self.conn, 2032, 3, "bill", "El", kr(900))
        rows = self.forecast()
        self.assertFalse(rows[2]["partial"])
        self.assertEqual((rows[3]["income"], rows[3]["bills"]), (kr(31000), kr(8900)))
        self.assertEqual(rows[3]["basis"], dict(year=2032, month=3, partial=[]))

    def test_changed_amount_in_partial_month_is_not_doubled(self):
        add(self.conn, 2032, 3, "net_salary", "Ny lönerad", kr(32000))
        rows = self.forecast()
        self.assertTrue(rows[2]["partial"])
        self.assertEqual((rows[3]["income"], rows[3]["bills"]), (kr(32000), kr(10000)))

    def test_single_occurrence_stops_and_zero_is_a_choice(self):
        series = self.conn.execute("SELECT series_key FROM items WHERE label='El'").fetchone()[0]
        add(self.conn, 2032, 3, "bill", "El", kr(1000), recurring=0, series_key=series)
        self.assertEqual(self.forecast()[3]["bills"], kr(9000))
        self.conn.execute("DELETE FROM months WHERE year=2032")
        add(self.conn, 2032, 3, "net_salary", "Lön", 0)
        add(self.conn, 2032, 3, "bill", "Hyra", kr(9000))
        rows = self.forecast()
        self.assertFalse(rows[2]["partial"])
        self.assertEqual(rows[3]["income"], 0)

    def test_done_month_is_the_new_budget(self):
        self.book()
        mid = calc.load_month(self.conn, 2032, 3)[0]["id"]
        self.conn.execute("INSERT INTO meta VALUES(?,'done')", (f"month-status-{mid}",))
        rows = self.forecast()
        self.assertFalse(rows[2]["partial"])
        self.assertEqual((rows[3]["income"], rows[3]["bills"]), (0, kr(250)))

    def test_partial_month_before_new_year(self):
        self.book(11)
        rows = planning.forecast(self.conn, 2033)
        self.assertEqual({(r["income"], r["bills"]) for r in rows}, {(kr(30000), kr(10250))})
        self.assertIn("November 2032", rows[0]["warnings"][0])

    def test_year_copy_warns_and_leaves_target(self):
        self.book()
        before = calc.load_month(self.conn, 2032, 3)
        path = "/api/month/2031/12/copy-year/"
        plan = self.c.req("POST", path + "preview", {})[1]
        self.assertEqual(plan["months"][2], dict(month=3, exists=True, partial=True))
        self.assertIn("Mars 2032 finns redan men verkar delvis ifylld", " ".join(plan["warnings"]))
        self.assertEqual(self.c.req("POST", path + "apply", {"revision": plan["revision"]})[0], 200)
        self.assertEqual(calc.load_month(self.conn, 2032, 3), before)


class Allocations(ServerMixin, unittest.TestCase):
    """Punkt 9. Kontot avgör om reserven redan har en avsättning."""

    def setUp(self):
        super().setUp()
        self.c.setup()
        self.tax = db.reserve_id(self.conn, "tax")
        self.old = add(self.conn, 2031, 4, "reserve_alloc", "Skattereserv", kr(510), account_id=self.tax)
        add(self.conn, 2031, 4, "bill", "Hyra", kr(9000))
        add(self.conn, 2031, 5, "bill", "El", kr(1000))
        self.conn.execute("UPDATE accounts SET name='Bilskatt prov' WHERE id=?", (self.tax,))

    def quick(self, amount, row=None, status=200):
        row = row or {}
        code, data, _ = self.c.req("POST", "/api/month/2031/5/allocation", dict(
            account_id=self.tax, amount=amount, item_id=row.get("id"), before=row.get("budget"), actual=row.get("actual")))
        self.assertEqual(code, status, data)
        return data

    def allocs(self, month=5):
        return [i for i in calc.load_month(self.conn, 2031, month)[1] if i["kind"] == "reserve_alloc"]

    def complete(self, **kw):
        plan = planning.preview(self.conn, (2031, 4), (2031, 5), **kw)
        planning.apply(self.conn, plan)
        return plan

    def test_renamed_account_keeps_single_allocation(self):
        for amount in (kr(520), 0):
            with self.subTest(amount=amount):
                self.conn.execute("DELETE FROM items WHERE month_id=(SELECT id FROM months WHERE month=5) AND label!='El'")
                self.quick(amount)
                plan = self.complete()
                self.assertEqual([r["label"] for r in plan["rows"]], ["Hyra"])
                self.assertEqual(plan["conflicts"], ["Skattereserv"])
                self.assertIn("Välj poster", " ".join(plan["notes"]))
                row, = self.allocs()
                self.assertEqual(row["budget"], amount)
                self.quick(kr(530), row)

    def test_explicit_choice_adds_part_once(self):
        self.quick(kr(520))
        plan = self.complete(mode="select", selected=[self.old])
        self.assertIn(f"utöver {money.fmt(kr(520))}", " ".join(plan["notes"]))
        self.assertEqual([i["budget"] for i in self.allocs()], [kr(520), kr(510)])
        self.assertEqual(self.complete(mode="select", selected=[self.old])["rows"], [])

    def test_deliberate_parts_are_kept(self):
        add(self.conn, 2031, 4, "reserve_alloc", "Del två", kr(90), account_id=self.tax)
        plan = self.complete()
        self.assertEqual([r["budget"] for r in plan["rows"] if r["kind"] == "reserve_alloc"], [kr(510), kr(90)])
        self.assertIn("Flera avsättningar", " ".join(plan["notes"]))
        # Den ena delen finns kvar. Den andra kan kompletteras.
        self.conn.execute("DELETE FROM items WHERE id=?", (self.allocs()[1]["id"],))
        self.assertEqual([r["label"] for r in self.complete()["rows"]], ["Del två"])
        year, _ = planning.preview_year(self.conn, (2031, 4))
        self.assertIn("Flera avsättningar", " ".join(year["warnings"]))

    def test_other_reserve_is_independent(self):
        other = self.conn.execute("INSERT INTO accounts(name,kind,purpose) VALUES('Resa prov','reserve','other')").lastrowid
        add(self.conn, 2031, 5, "reserve_alloc", "Resa", kr(100), account_id=other)
        self.assertIn("Skattereserv", [r["label"] for r in self.complete()["rows"]])


class Calculator(unittest.TestCase):
    """Punkt 28. Samma avrundning som övriga belopp."""

    def total(self, **row):
        return calc.calc_preview("fri", {"rows": [{"label": "Prov", **row}]})["total"]

    def test_half_ore(self):
        result = calc.calc_preview("fri", {"rows": [{"label": "Prov", "amount": "101", "per_months": 8}]})
        self.assertEqual(result["total"], 1263)
        self.assertIn(f"{money.fmt(kr(101))} × 1 / 8 mån × 100 % = {money.fmt(1263)}", result["lines"][0]["text"])
        self.assertEqual(self.total(amount="-101", per_months=8), -1263)
        self.assertEqual(self.total(amount="0,01", qty="0,5"), 1)
        # En tidig division får inte flytta ett exakt halvt öre.
        self.assertEqual(self.total(amount="0,01", per_months=3, share_pct=150), 1)
        self.assertEqual(self.total(amount="1,15", qty="1,1", share_pct="100"), 127)

    def test_support_uses_same_rule(self):
        result = calc.calc_preview("underhall", {"persons": [
            {"name": "A", "monthly": "100", "days": "2,5", "deduction_per_day": "0,01"}]})
        self.assertEqual(result["total"], 9997)
        self.assertIn("2.5 dagar", result["lines"][0]["text"])

    def test_invalid_and_extreme(self):
        for row in (dict(qty="nan"), dict(qty="inf"), dict(qty="1e999999"), dict(qty="abc"),
                    dict(qty="1e300"), dict(per_months="1e-300"), dict(per_months="1e-999999")):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.total(amount="100", **row)


if __name__ == "__main__":
    unittest.main()
