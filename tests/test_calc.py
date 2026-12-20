"""Acceptansprov för den ekonomiska kärnan (fiktiva belopp)."""
import unittest

from app import calc, db, money
from tests.helpers import TempDataMixin, kr


def add(conn, y, m, kind, label, amount, **kw):
    mid, _ = db.get_or_create_month(conn, y, m)
    cols = {"month_id": mid, "kind": kind, "label": label, "budget": amount, "series_key": kw.pop("series_key", db.new_series()), **kw}
    cur = conn.execute(f"INSERT INTO items({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})", list(cols.values()))
    return cur.lastrowid


def base_month(conn, y=2025, m=1):
    mid, _ = db.get_or_create_month(conn, y, m)
    conn.execute("UPDATE months SET gross=?, living_budget=? WHERE id=?", (kr(40000), kr(10000), mid))
    add(conn, y, m, "net_salary", "Lön", kr(30000))
    add(conn, y, m, "other_income", "Övrigt netto", kr(2000))
    add(conn, y, m, "bill", "Fasta räkningar", kr(12000))
    add(conn, y, m, "card_sub", "Abonnemang", kr(600))
    add(conn, y, m, "autogiro", "Autogiro", kr(2400))
    add(conn, y, m, "reserve_alloc", "Transport", kr(2000), account_id=db.reserve_id(conn, "transport"))
    add(conn, y, m, "reserve_alloc", "Skattereserv", kr(500), account_id=db.reserve_id(conn, "tax"))


class MoneyTest(unittest.TestCase):
    def test_parse_and_format(self):
        self.assertEqual(money.to_ore("1 234,50"), 123450)
        self.assertEqual(money.to_ore("−500 kr"), -50000)
        self.assertEqual(money.to_ore("1.234,5"), 123450)
        self.assertEqual(money.to_ore("12.50"), 1250)
        self.assertEqual(money.to_ore(0.1 + 0.2), 30)
        self.assertEqual(money.fmt(-1450000), "−14 500,00 kr")
        self.assertEqual(money.fmt(None), "okänt")
        with self.assertRaises(money.AmountError):
            money.to_ore("abc")


class MonthBudgetTest(TempDataMixin, unittest.TestCase):
    def test_acceptance_month(self):
        base_month(self.conn)
        _, _, s = calc.month_summary(self.conn, 2025, 1)
        self.assertEqual(s["gross"], kr(40000))
        self.assertEqual(s["income_total"], kr(32000))       # brutto ingår inte i netto
        self.assertEqual(s["bills_total"], kr(15000))
        self.assertEqual(s["left"], kr(17000))
        self.assertEqual(s["disposable"], kr(14500))
        self.assertEqual(s["per_week"], kr(2500))
        self.assertEqual(s["extra"], kr(4500))
        self.assertIn("= 17 000,00 kr", s["formulas"]["left"]["text"])
        for key in ("income", "bills", "left", "disposable", "extra", "per_week", "remaining", "cashflow"):
            self.assertIn("text", s["formulas"][key])

    def test_reserve_payment_does_not_hit_disposable_twice(self):
        base_month(self.conn)
        tax = db.reserve_id(self.conn, "tax")
        self.conn.execute("UPDATE accounts SET opening=?, opening_year=2025, opening_month=1 WHERE id=?", (kr(1500), tax))
        add(self.conn, 2025, 1, "reserve_payment", "Fordonsskatt", kr(1500), account_id=tax, recurring=0)
        _, _, s = calc.month_summary(self.conn, 2025, 1)
        self.assertEqual(s["disposable"], kr(14500))
        self.assertEqual(s["cashflow"]["reserve_payments"], kr(1500))   # verklig betalning syns i kassaflödet
        led = calc.account_ledger(self.conn, tax)
        self.assertEqual(led["rows"][0]["closing"], kr(500))
        self.assertEqual(s["warnings"], [])

    def test_three_months_tax_reserve(self):
        tax = db.reserve_id(self.conn, "tax")
        self.conn.execute("UPDATE accounts SET opening=0, opening_year=2025, opening_month=1 WHERE id=?", (tax,))
        disp = []
        for m in (1, 2, 3):
            add(self.conn, 2025, m, "net_salary", "Lön", kr(30000))
            add(self.conn, 2025, m, "reserve_alloc", "Skattereserv", kr(500), account_id=tax)
            if m == 3:
                add(self.conn, 2025, m, "reserve_payment", "Fordonsskatt", kr(1500), account_id=tax, recurring=0)
            disp.append(calc.month_summary(self.conn, 2025, m)[2]["disposable"])
        self.assertEqual(disp, [kr(29500)] * 3)  # minskar med 500 varje månad, även månad tre
        led = calc.account_ledger(self.conn, tax)
        self.assertEqual([r["closing"] for r in led["rows"]], [kr(500), kr(1000), 0])
        y = calc.year_summary(self.conn, 2025)
        self.assertEqual(y["tax_paid"], kr(1500))      # årets faktiska skattekostnad
        self.assertEqual(y["tax_alloc"], kr(1500))
        self.assertEqual(y["totals"]["allocs_total"], kr(1500))  # ingen ytterligare kostnad för överföringen

    def test_unknown_opening_and_shortage_questions(self):
        tax = db.reserve_id(self.conn, "tax")
        add(self.conn, 2025, 1, "reserve_alloc", "Skattereserv", kr(500), account_id=tax)
        add(self.conn, 2025, 1, "reserve_payment", "Fordonsskatt", kr(1500), account_id=tax, recurring=0)
        w = calc.month_summary(self.conn, 2025, 1)[2]["warnings"]
        self.assertEqual(w[0]["type"], "reserve_unknown")
        self.assertIsNone(calc.account_ledger(self.conn, tax)["balance"])  # okänt, inte 0
        self.conn.execute("UPDATE accounts SET opening=0 WHERE id=?", (tax,))
        w = calc.month_summary(self.conn, 2025, 1)[2]["warnings"]
        self.assertEqual(w[0]["type"], "reserve_shortage")
        self.assertEqual(w[0]["shortage"], kr(1000))

    def test_debt(self):
        did = self.conn.execute("INSERT INTO debts(name, opening, opening_year, opening_month) VALUES('Billån', ?, 2025, 1)",
                                (kr(20000),)).lastrowid
        add(self.conn, 2025, 1, "debt_payment", "Billån", calc.debt_payment_amount(kr(800), kr(200)),
            debt_id=did, amort=kr(800), interest=kr(200))
        led = calc.debt_ledger(self.conn, did)
        self.assertEqual(led["balance"], kr(19200))
        _, _, s = calc.month_summary(self.conn, 2025, 1)
        self.assertEqual(s["bills_total"], kr(1000))   # utbetalt
        self.assertEqual(s["debt_part"], kr(1000))

    def test_negative_budget_shows_minus(self):
        add(self.conn, 2025, 1, "net_salary", "Lön", kr(10000))
        add(self.conn, 2025, 1, "bill", "Hyra", kr(12000))
        _, _, s = calc.month_summary(self.conn, 2025, 1)
        self.assertEqual(s["left"], kr(-2000))
        self.assertTrue(s["formulas"]["left"]["text"].endswith("−2 000,00 kr"))

    def test_savings_separated_and_credit_card(self):
        add(self.conn, 2025, 1, "net_salary", "Lön", kr(20000))
        add(self.conn, 2025, 1, "savings_transfer", "Buffert", kr(1000))
        add(self.conn, 2025, 1, "card_sub", "Streaming", kr(100), method="kreditkort")
        add(self.conn, 2025, 1, "card_invoice", "Kortfaktura", kr(900), recurring=0)
        _, _, s = calc.month_summary(self.conn, 2025, 1)
        self.assertEqual(s["savings_part"], kr(1000))
        self.assertEqual(s["consumption_part"], kr(100))
        self.assertEqual(s["disposable"], kr(18900))            # faktura belastar inte budget
        self.assertEqual(s["cashflow"]["on_credit_card"], kr(100))
        self.assertEqual(s["cashflow"]["card_invoices"], kr(900))

    def test_actual_overrides_budget_and_remaining(self):
        add(self.conn, 2025, 1, "net_salary", "Lön", kr(20000))
        a = add(self.conn, 2025, 1, "bill", "El", kr(700))
        add(self.conn, 2025, 1, "bill", "Hyra", kr(8000), paid=1)
        self.conn.execute("UPDATE items SET actual=? WHERE id=?", (kr(820), a))
        _, _, s = calc.month_summary(self.conn, 2025, 1)
        self.assertEqual(s["bills_total"], kr(8820))
        self.assertEqual(s["remaining"], kr(820))
        self.assertEqual(s["budget_bills"], kr(8700))

    def test_copy_month_keeps_history(self):
        base_month(self.conn, 2025, 12)
        mid = self.conn.execute("SELECT id FROM months WHERE year=2025 AND month=12").fetchone()[0]
        self.conn.execute("UPDATE items SET paid=1, actual=budget+100 WHERE month_id=?", (mid,))
        add(self.conn, 2025, 12, "bill", "Engångsköp", kr(999), recurring=0)
        before = [dict(r) for r in self.conn.execute("SELECT * FROM items WHERE month_id=? ORDER BY id", (mid,))]
        r = calc.copy_month(self.conn, (2025, 12), (2026, 1))     # årsskifte
        self.assertTrue(r["created"])
        self.assertEqual(r["added"], 7)
        new = [dict(x) for x in self.conn.execute(
            "SELECT i.* FROM items i JOIN months mo ON mo.id=i.month_id WHERE mo.year=2026 AND mo.month=1")]
        self.assertTrue(all(i["paid"] == 0 and i["actual"] is None for i in new))
        self.assertNotIn("Engångsköp", [i["label"] for i in new])
        after = [dict(r) for r in self.conn.execute("SELECT * FROM items WHERE month_id=? ORDER BY id", (mid,))]
        self.assertEqual(before, after)
        # kör igen: inga dubbletter och ändrad post i målmånaden skrivs inte över
        self.conn.execute("UPDATE items SET budget=1 WHERE id=?", (new[0]["id"],))
        r2 = calc.copy_month(self.conn, (2025, 12), (2026, 1))
        self.assertEqual(r2["added"], 0)
        self.assertEqual(self.conn.execute("SELECT budget FROM items WHERE id=?", (new[0]["id"],)).fetchone()[0], 1)

    def test_year_summary_and_drill(self):
        base_month(self.conn, 2025, 1)
        base_month(self.conn, 2025, 2)
        base_month(self.conn, 2024, 1)
        y = calc.year_summary(self.conn, 2025)
        self.assertEqual(y["totals"]["income_total"], kr(64000))
        self.assertEqual(len(y["months"]), 12)
        self.assertEqual(sum(1 for m in y["months"] if m["exists"]), 2)
        items = calc.drill(self.conn, 2025, "bills_total", 2)
        self.assertEqual(sum(calc.eff(i) for i in items), kr(15000))

    def test_calc_preview(self):
        p = calc.calc_preview("underhall", {"persons": [
            {"name": "Barn A", "monthly": "1500", "days": 6, "deduction_per_day": "40"},
            {"name": "Barn B", "monthly": "1500", "days": 50, "deduction_per_day": "40"}]})
        self.assertEqual(p["lines"][0]["amount"], kr(1260))
        self.assertEqual(p["lines"][1]["amount"], 0)   # golv 0
        p = calc.calc_preview("fordon", {"rows": [{"label": "Fordonsskatt", "amount": "1500", "per_months": 12},
                                                   {"label": "Parkering", "amount": "600", "share_pct": 50}]})
        self.assertEqual(p["total"], kr(125) + kr(300))


if __name__ == "__main__":
    unittest.main()
