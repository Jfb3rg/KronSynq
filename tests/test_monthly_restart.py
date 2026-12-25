"""Fiktiva abonnemang med uppehåll samt flera separata sparkonton."""
import unittest

from app import calc, db, planning, server
from tests.helpers import ServerMixin, kr
from tests.test_calc import add


class MonthlyRestart(ServerMixin, unittest.TestCase):
    path = "/api/month/2032/8"

    def setUp(self):
        super().setUp()
        self.c.setup()

    def restart(self, entry, price=95):
        return self.c.req("POST", self.path + "/restart-sub",
                          dict(revision=entry["revision"], budget=kr(price)))[:2]

    def test_existing_and_missing(self):
        c = self.conn
        add(c, 2032, 1, "card_sub", "Filmtest", kr(82), actual=kr(81), paid=1)
        add(c, 2032, 2, "card_sub", "Musiktest", kr(61), method="kreditkort", category="Ljud")
        rid = add(c, 2032, 8, "card_sub", "Filmtest", 0, source_ref="8!G6")
        add(c, 2032, 8, "card_sub", "Nytt", 0)
        add(c, 2032, 9, "card_sub", "Filmtest", kr(141))
        add(c, 2033, 1, "card_sub", "Senare", kr(51))
        status, data, _ = self.c.req("GET", self.path)
        self.assertEqual(status, 200)
        entries = {e["label"]: e for e in data["restart"]}
        self.assertEqual(set(entries), {"Filmtest", "Musiktest", "Nytt"})
        self.assertEqual(entries["Filmtest"]["previous"], kr(81))
        self.assertIsNone(entries["Nytt"]["previous"])
        self.assertEqual(self.restart(entries["Filmtest"], 0)[0], 400)
        status, result = self.restart(entries["Filmtest"])
        self.assertEqual(status, 200, result)
        self.assertEqual(self.restart(entries["Filmtest"])[0], 409)
        self.assertEqual(self.restart(entries["Musiktest"], 65)[0], 200)
        rows = calc.load_month(c, 2032, 8)[1]
        self.assertEqual(len(rows), 3)
        music = next(r for r in rows if r["label"] == "Musiktest")
        self.assertEqual((music["method"], music["category"]), ("kreditkort", "Ljud"))
        self.assertEqual(calc.month_summary(c, 2032, 8)[2]["remaining"], kr(95))
        row = next(r for r in rows if r["id"] == rid)
        self.assertEqual((row["source_ref"], row["budget"], row["actual"], row["paid"]), ("8!G6", kr(95), None, 0))
        history = server.subscription_history(c, 2032)
        film = next(r["months"] for r in history if r["name"] == "Filmtest")
        self.assertEqual(film[0]["booked"], kr(81))
        self.assertEqual(film[1:7], [None] * 6)
        self.assertEqual((film[7]["plan"], film[8]["plan"]), (kr(95), kr(141)))

    def test_protect_edited_and_booked_rows(self):
        c = self.conn
        for label in ("Bokad", "Gratis", "Betald", "Ändrad"):
            add(c, 2032, 3, "card_sub", label, kr(47))
        add(c, 2032, 8, "bill", "BOKAD", kr(45))
        add(c, 2032, 8, "card_sub", "Gratis", 0, actual=0)
        add(c, 2032, 8, "card_sub", "Betald", 0, paid=1)
        rid = add(c, 2032, 8, "card_sub", "Ändrad", 0)
        entry, = server.restart_candidates(c, 2032, 8)
        self.assertEqual(entry["item_id"], rid)
        c.execute("UPDATE items SET note='Ny text' WHERE id=?", (rid,))
        self.assertEqual(self.restart(entry)[0], 409)
        self.assertEqual(c.execute("SELECT budget FROM items WHERE id=?", (rid,)).fetchone()[0], 0)

    def test_plan_and_booked_savings(self):
        c = self.conn
        a, b = [c.execute("INSERT INTO accounts(name,kind,opening,opening_year,opening_month) "
                          "VALUES(?,'savings',0,2032,1)", (n,)).lastrowid for n in ("A", "B")]
        add(c, 2032, 8, "savings_transfer", "Plan", kr(40), account_id=a)
        add(c, 2032, 8, "savings_transfer", "Betald", kr(70), account_id=b, paid=1)
        add(c, 2032, 8, "savings_transfer", "Utfall", kr(90), account_id=b, actual=kr(81), paid=1)
        add(c, 2032, 8, "savings_transfer", "Noll", kr(36), account_id=b, paid=1, actual=0)
        add(c, 2032, 8, "savings_transfer", "Oplacerad", kr(12))
        month = calc.month_summary(c, 2032, 8)[2]
        year = calc.year_summary(c, 2032)["totals"]
        for key, amount in (("savings_budget", 248), ("savings_actual", 151)):
            self.assertEqual(month[key], kr(amount))
            self.assertEqual(year[key], kr(amount))
            self.assertEqual(sum(map(calc.eff, calc.drill(c, 2032, key))), kr(amount))
        self.assertEqual(month["bills_total"], kr(203))
        self.assertEqual(calc.account_ledger(c, a, calendar_year=2032)["actual_balance"], 0)
        self.assertEqual(calc.account_ledger(c, b, calendar_year=2032)["actual_balance"], kr(151))
        status, _, _ = self.c.req("POST", "/api/items", dict(year=2032, month=8, kind="savings_transfer",
            label="Test", budget=kr(10), account_id=db.reserve_id(c, "tax")))
        self.assertEqual(status, 400)

    def test_copy_savings_with_and_without_account(self):
        c = self.conn
        a, b = [c.execute("INSERT INTO accounts(name,kind) VALUES(?,'savings')", (n,)).lastrowid
                for n in ("A", "B")]
        add(c, 2032, 8, "savings_transfer", "Resor", kr(43), account_id=a, recurring=1)
        add(c, 2032, 9, "savings_transfer", "Resor", kr(43))
        add(c, 2032, 10, "savings_transfer", "Resor", kr(47), account_id=b)
        plan = planning.preview(c, (2032, 8), (2032, 9))
        self.assertEqual((plan["rows"], plan["conflicts"]), ([], ["Resor"]))
        plan = planning.preview(c, (2032, 8), (2032, 10))
        self.assertEqual([r["account_id"] for r in plan["rows"]], [a])

    def test_custom_reserve(self):
        data = dict(kind="reserve", name="Prov", purpose="other:Cykelservice")
        status, _, _ = self.c.req("POST", "/api/accounts", data)
        self.assertEqual(status, 200)
        self.assertEqual(self.conn.execute("SELECT purpose FROM accounts WHERE name='Prov'").fetchone()[0], data["purpose"])
        for bad in ("other:  ", "other:" + "a" * 61):
            self.assertEqual(self.c.req("POST", "/api/accounts", dict(data, purpose=bad))[0], 400)
