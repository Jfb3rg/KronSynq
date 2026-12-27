"""Tester med påhittade konton och valutakurser."""

import datetime
import io
import os
import sqlite3
import unittest
from unittest.mock import patch

import openpyxl

from app import backup, calc, db, fx_quote, server, xlsx_import, xlsx_export
from tests.helpers import ServerMixin, TempDataMixin, XLSX, kr


class Upgrade(TempDataMixin, unittest.TestCase):
    def test_backup_before_upgrade(self):
        old = os.path.join(self.tmp, "old.sqlite")
        with sqlite3.connect(old) as c:
            c.executescript(db.SCHEMA)
            c.execute("INSERT INTO meta VALUES('schema_version','1')")
            c.execute(
                "INSERT INTO accounts(name,kind,purpose,opening) VALUES('Fordonsskatt','reserve','tax',100)"
            )
            c.execute("INSERT INTO months(year,month) VALUES(2027,1)")
            c.execute(
                "INSERT INTO items(month_id,kind,budget,account_id) VALUES(1,'reserve_alloc',12345,1)"
            )
        c.close()
        db.init_db(old)
        db.init_db(old)
        copies = backup.list_backups()
        self.assertEqual(len(copies), 1)
        for path, version in [(old, str(db.SCHEMA_VERSION)), (backup.backup_path(copies[0]["name"]), "1")]:
            c = db.connect(path)
            self.assertEqual(
                c.execute(
                    "SELECT value FROM meta WHERE key='schema_version'"
                ).fetchone()[0],
                version,
            )
            self.assertEqual(c.execute("SELECT budget FROM items").fetchone()[0], 12345)
            if version == str(db.SCHEMA_VERSION):
                self.assertEqual(
                    tuple(
                        c.execute("SELECT separate,opening FROM accounts").fetchone()
                    ),
                    (1, 100),
                )
            c.close()

    def test_export_lenses(self):
        book = openpyxl.load_workbook(XLSX)
        s = book["3"]
        s["G15"] = "Kontaktlinser"
        s["H15"] = 999
        buf = io.BytesIO()
        book.save(buf)
        p = xlsx_import.analyze(buf.getvalue(), 2030)
        with db.tx(self.conn):
            xlsx_import.commit(self.conn, p)
        items = calc.load_month(self.conn, 2030, 3)[1]
        tax = db.reserve_id(self.conn, "tax")
        self.assertEqual(
            [i["account_id"] for i in items if i["kind"] == "reserve_payment"],
            [tax, tax],
        )
        self.conn.execute("UPDATE items SET paid=1 WHERE kind='reserve_payment'")
        annual = calc.year_summary(self.conn, 2030)
        self.assertEqual(annual["tax_actual"], kr(1500))
        self.assertEqual(annual["lenses_actual"], kr(999))
        self.assertEqual(
            calc.month_summary(self.conn, 2030, 3)[2]["disposable"], kr(14500)
        )
        self.conn.execute(
            "INSERT INTO items(month_id,kind,label,budget) VALUES(?,'card_invoice','Kort',7654)",
            (items[0]["month_id"],),
        )
        tr = db.reserve_id(self.conn, "transport")
        self.conn.execute(
            "INSERT INTO items(month_id,kind,label,budget,account_id) VALUES(?,'reserve_payment','Däck',8000,?)",
            (items[0]["month_id"], tr),
        )
        data = xlsx_export.build(self.conn, 2030)
        sheet = openpyxl.load_workbook(io.BytesIO(data))["3"]
        self.assertEqual((sheet["H14"].value, sheet["H15"].value), (1500, 999))
        with db.tx(self.conn):
            xlsx_import.commit(self.conn, xlsx_import.analyze(data, 2031))
        sm = calc.month_summary(self.conn, 2031, 3)[2]
        self.assertEqual(sm["reserve_payments"], kr(2579))
        self.assertEqual(sm["card_invoices"], 7654)
        self.assertEqual(
            next(
                i["account_id"]
                for i in calc.load_month(self.conn, 2031, 3)[1]
                if i["label"] == "Däck"
            ),
            tr,
        )
        self.conn.execute(
            "UPDATE items SET label='Tidigare namn' WHERE source_ref='3!C23'"
        )
        self.conn.execute(
            "UPDATE items SET kind='bill', account_id=NULL WHERE source_ref='3!H15'"
        )
        with db.tx(self.conn):
            xlsx_import.commit(self.conn, p, strategies={"3": "merge"})
        refs = [i["source_ref"] for i in calc.load_month(self.conn, 2030, 3)[1]]
        self.assertEqual((refs.count("3!H15"), refs.count("3!C23")), (1, 1))


class Separate(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.tax = db.reserve_id(self.conn, "tax")
        self.transport = db.reserve_id(self.conn, "transport")
        self.conn.execute("UPDATE accounts SET opening=0")
        self.path = "/api/month/2032/1"
        self.call(self.path)

    def call(self, path, method="POST", expected=200, **body):
        status, data, _ = self.c.req(method, path, body)
        self.assertEqual(status, expected, data)
        return data

    def test_separate_paid_once(self):
        def add(kind, budget, **kw):
            return self.call(
                "/api/items",
                year=2032,
                month=1,
                kind=kind,
                paid=True,
                budget=budget,
                **kw,
            )

        add("net_salary", kr(25000))
        add("reserve_alloc", kr(1000), account_id=self.tax)
        add("reserve_payment", kr(600), account_id=self.tax, payment_class="tax")
        data = add(
            "reserve_payment", kr(150), account_id=self.tax, payment_class="lenses"
        )
        sm = data["summary"]
        self.assertEqual(sm["disposable"], kr(24000))
        self.assertEqual(sm["real"]["net"], kr(24250))
        self.assertEqual(calc.account_ledger(self.conn, 1)["balance"], kr(24000))
        self.assertEqual(calc.account_ledger(self.conn, self.tax)["balance"], kr(250))
        self.call(f"/api/accounts/{self.tax}", "PATCH", annual_cost=kr(10800))
        data = self.call(
            f"/api/accounts/{self.tax}/check", year=2032, month=1, balance=kr(270)
        )
        view = next(a["overview"] for a in data["accounts"] if a["id"] == self.tax)
        self.assertEqual(view["monthly"], kr(900))
        self.assertEqual(view["margin"], kr(1200))
        self.assertEqual(view["plan"][0]["closing"], kr(270))
        self.assertEqual(view["plan"][1]["closing"], kr(270))  # Skapa inga insättningar i tomma månader.
        self.call("/api/month/2032/2")
        end = calc.account_ledger(self.conn, self.tax)["rows"][-1]
        self.assertEqual(end["opening"], kr(270))
        self.assertEqual(end["actual_opening"], kr(270))

    def test_single_edit_is_local(self):
        for aid in [self.tax, self.transport]:
            path = self.path + "/allocation"
            data = self.call(path, account_id=aid, amount=12345)
            i = data["items"][-1]
            self.call(path, account_id=aid, amount=11111, expected=409)
            self.call(path, account_id=aid, item_id=i["id"], before=12345, amount=12000)
        self.call("/api/month/2032/2", copy_from=dict(year=2032, month=1))
        i = calc.load_month(self.conn, 2032, 2)[1][0]
        self.call(
            "/api/month/2032/2/allocation",
            account_id=self.tax,
            item_id=i["id"],
            before=12000,
            amount=0,
        )
        self.assertEqual(
            calc.month_summary(self.conn, 2032, 1)[2]["allocs_total"], 24000
        )
        self.assertEqual(
            calc.month_summary(self.conn, 2032, 2)[2]["allocs_total"], 12000
        )

    def test_fx_snapshot(self):
        fx_quote.clear_cache()
        with patch.object(
            server,
            "AUTO_FX_FETCHER",
            return_value={
                "date": datetime.date.today().isoformat(),
                "rates": {"EUR": 11.25},
            },
        ):
            q = self.call("/api/fx/quote", currency="eur", amount=1500)
        fx_quote.clear_cache()
        self.assertEqual(q["sek"], 16875)
        data = self.call("/api/items", year=2032, month=1, budget=q["sek"], budget_fx=q)
        path = "/api/items/" + str(data["item_id"])
        self.assertEqual(
            self.call(path, "PATCH", paid=True)["items"][0]["budget_fx"]["amount"], 1500
        )
        self.call(path, "PATCH", budget=100, budget_fx=q, expected=400)
        self.assertIsNone(self.call(path, "PATCH", budget=100)["items"][0]["budget_fx"])
