"""Insättningar och daterade marknadsvärden för ett fiktivt ISK."""
import io
import unittest
from pathlib import Path

import openpyxl

from app import calc, db, server, xlsx_import, xlsx_export
from tests.helpers import ServerMixin, kr
from tests.test_calc import add


class Investment(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.aid = self.conn.execute("INSERT INTO accounts(name,kind,purpose) VALUES('Provkonto','savings','isk')").lastrowid
        self.path = f"/api/accounts/{self.aid}/valuation"

    def save(self, day, value, expected=200, **extra):
        status, data, _ = self.c.req("POST", self.path, dict(date=day, amount=value, **extra))
        self.assertEqual(status, expected, data)

    def test_deposits_and_valuation_are_independent(self):
        c = self.conn
        for year, month in [(2020, 10), (2020, 11), (2020, 12), (2021, 1)]:
            add(c, year, month, "savings_transfer", "Fondtest", kr(71), account_id=self.aid, method="autogiro")
        ledger = lambda: calc.account_ledger(c, self.aid, calendar_year=2020)
        self.assertIsNone(ledger()["actual_balance"])
        self.save("2020-11-03", kr(412))
        self.save("2020-11-16", kr(380))
        old = ledger()
        self.assertIsNone(old["rows"][9]["actual_closing"])
        self.assertEqual(old["actual_balance"], kr(380))
        self.assertEqual(old["actual_as_of"], "2020-11-16")
        self.assertIsNone(old["balance"])
        self.save("2021-01-03", kr(419))
        self.assertEqual(old, ledger())
        self.assertEqual(calc.year_summary(c, 2020)["totals"]["savings_actual"], kr(213))
        self.assertEqual(calc.account_ledger(c, self.aid, calendar_year=2021)["actual_balance"], kr(419))
        self.save("2020-11-16", kr(15), 409)
        self.save("2020-11-16", 0, before=kr(380))
        self.assertEqual(ledger()["actual_balance"], 0)
        self.save("2020-11-16", None, remove=True, before=0)
        self.assertEqual(ledger()["actual_balance"], kr(412))
        self.save("2199-01-01", kr(500), 400)
        self.save("2020-11-12", -10, 400)

    def test_name_rule_and_unlinked_rows(self):
        Path(self.tmp, "isk-namn.txt").write_text("Prov fond\n")
        for label in ("Prov  Fond", "Prov fond extra"):
            add(self.conn, 2021, 1, "savings_transfer", label, kr(19), method="autogiro")
        mo = server.month_payload(self.conn, 2021, 1)
        self.assertEqual([i["investment"] for i in mo["items"]], [True, False])
        self.assertEqual([i["account_id"] for i in mo["items"]], [None, None])
        self.assertEqual(mo["summary"]["savings_actual"], kr(38))

    def test_archive_valuation_and_export(self):
        self.save("2020-03-26", kr(190))
        self.c.req("GET", "/api/accounts?year=2020")
        self.assertEqual(self.c.req("DELETE", f"/api/accounts/{self.aid}?year=2020")[0], 200)
        year = calc.year_summary(self.conn, 2020)
        account = next(a for a in year["balances"]["accounts"] if a["id"] == self.aid)
        self.assertEqual(account["actual_balance"], kr(190))
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_export.build(self.conn, 2020)), data_only=True)
        row = next(r for r in wb["Spar1"].values if r[1] == "Provkonto")
        self.assertEqual((row[2], row[4], row[5]), ("ISK / fonder", 190, "2020-03-26"))

    def test_export_import_undo_preserves_later_market_value(self):
        c = self.conn
        add(c, 2020, 2, "savings_transfer", "Provpost", kr(43), account_id=self.aid, method="autogiro")
        data = xlsx_export.build(c, 2020)
        c.execute("DELETE FROM items")
        c.execute("DELETE FROM accounts WHERE id=?", (self.aid,))
        with db.tx(c):
            batch, _ = xlsx_import.commit(c, xlsx_import.analyze(data, 2021, None, "prov.xlsx", c))
        row = c.execute("SELECT id,kind,purpose FROM accounts WHERE name='Provkonto'").fetchone()
        self.assertEqual((row["kind"], row["purpose"]), ("savings", "isk"))
        c.execute("INSERT INTO investment_values VALUES(?,'2021-05-01',879)", (row["id"],))
        with db.tx(c):
            xlsx_import.undo(c, batch)
        self.assertEqual(c.execute("SELECT amount FROM investment_values").fetchone()[0], 879)
