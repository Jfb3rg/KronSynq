"""Fiktiva konton. Vardagsutgifter följs enbart genom avstämning."""
import unittest
from unittest.mock import patch

from app import backup, calc, db, planning
from tests import test_ui
from tests.helpers import PASSWORD, ServerMixin, kr
from tests.test_calc import add


class Accounts104(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.conn.execute("UPDATE accounts SET opening=?,opening_year=2030,opening_month=12 WHERE id=1", (kr(9000),))
        self.s = self.create("Buffert", "savings", kr(5000))
        self.child = self.create("Barn", "child_savings", 0)
        self.conn.execute("UPDATE accounts SET goal=? WHERE id=?", (kr(6001), self.s))
        for y, m in [(2030, 12), (2031, 1), (2031, 2)]:
            db.get_or_create_month(self.conn, y, m)
        self.conn.execute("UPDATE months SET living_budget=? WHERE year=2031 AND month=1", (kr(2000),))
        self.url = "month/2031/1"

    def create(self, name, kind, value, purpose=""):
        return self.conn.execute(
            "INSERT INTO accounts(name,kind,opening,opening_year,opening_month,purpose) VALUES(?,?,?,2030,12,?)",
            (name, kind, value, purpose)).lastrowid

    def request(self, method, path, status=200, **values):
        code, result, _ = self.c.req(method, "/api/" + path, values or None)
        self.assertEqual(code, status, result if code != status else "")
        return result

    def accounts(self, year=2031):
        return {a["id"]: a for a in self.request("GET", f"accounts?year={year}")["accounts"]}

    def move(self, source, target, amount=kr(400), status=200, month=1):
        accounts = self.accounts()
        data = dict(year=2031, month=month, source=source, target=target, amount=amount,
                    revisions=[accounts[a]["ledger"][month - 1].get("revision") for a in (source, target)])
        self.request("POST", "transfers", status, **data)
        return data

    def check(self, aid, balance, status=200):
        a = self.accounts()[aid]
        row = a["ledger"][0]
        data = dict(year=2031, month=1, before=row["check"], balance=balance,
                    expected=row["before_check"], revision=a["revision"])
        self.request("POST", f"accounts/{aid}/check", status, **data)
        return data

    def test_only_balance_not_consumption(self):
        old = self.accounts(2030)[1]
        summary = self.request("GET", self.url)["summary"]
        self.assertEqual(summary["real"]["out"], 0)
        self.assertEqual(summary["living_budget"], kr(2000))
        self.assertEqual(self.accounts()[1]["balance"], kr(7000))
        before = self.check(1, kr(7200))
        rows = self.accounts()[1]["ledger"]
        self.assertEqual(rows[0]["difference"], -kr(1800))
        self.assertEqual(rows[1]["actual_opening"], kr(7200))
        self.assertEqual(self.request("GET", self.url)["summary"], summary)
        self.assertEqual(self.accounts(2030)[1], old)
        self.request("POST", "accounts/1/check", 409, **before)
        self.check(1, None)
        self.assertEqual(self.accounts()[1]["actual_balance"], kr(9000))
        self.assertEqual(self.accounts()[1]["balance"], kr(7000))

    def test_unknown_zero_and_isk(self):
        empty = self.create("Okänt", "savings", None)
        self.check(empty, 0)
        self.assertIsNone(self.accounts()[empty]["ledger"][0]["difference"])
        self.assertEqual(self.accounts()[empty]["actual_balance"], 0)
        self.check(empty, None)
        self.assertIsNone(self.accounts()[empty]["actual_balance"])
        self.check(self.create("Fond", "savings", None, "isk"), 0, 400)
        self.check(self.child, kr(770))
        self.assertEqual(self.accounts()[self.child]["actual_balance"], kr(770))

    def test_move_once_and_undo(self):
        initial = self.accounts()
        previous = self.accounts(2030)
        old = self.request("GET", self.url)["summary"]
        data = self.move(self.s, 1)
        self.request("POST", "transfers", 409, **data)
        a = self.accounts()
        self.assertEqual(a[1]["actual_balance"], kr(9400))
        self.assertEqual(a[1]["balance"], kr(7400))
        self.assertEqual(a[self.s]["actual_balance"], kr(4600))
        self.assertEqual(a[self.s]["balance"], kr(4600))
        self.assertEqual(previous, self.accounts(2030))
        now = self.request("GET", self.url)["summary"]
        for key in ("income_total", "bills_total", "extra", "savings_actual", "consumption_part"):
            self.assertEqual(old[key], now[key])
        self.assertEqual(now["real"]["net"], 0)
        self.assertEqual(now["real"]["payroll_net"], kr(400))
        t, = self.request("GET", "accounts?year=2031")["transfers"]
        path = "transfers/" + t["id"]
        self.request("DELETE", path, 409, revision="gammal")
        self.request("DELETE", path, revision=t["revision"])
        self.assertEqual(self.accounts(), initial)
        self.request("DELETE", path, 409, revision=t["revision"])

    def test_move_child_clear_and_restore(self):
        add(self.conn, 2031, 1, "bill", "Avgift", kr(100), paid=1)
        stale = self.request("GET", self.url)["clear"]["revision"]
        self.move(self.s, self.child)
        self.request("DELETE", self.url, 409, password=PASSWORD, revision=stale)
        self.assertEqual(self.accounts()[self.child]["actual_balance"], kr(400))
        self.check(self.s, kr(4400))
        self.move(self.child, self.s, status=409)
        before = self.accounts()
        for mode in ("reset", "remove"):
            revision = self.request("GET", self.url)["clear"]["revision"]
            self.request("POST" if mode == "reset" else "DELETE", self.url+("/reset" if mode == "reset" else ""),
                         password=PASSWORD, revision=revision)
            self.assertEqual(self.accounts()[self.child]["actual_balance"], kr(400) if mode == "reset" else 0)
            change = self.request("GET", self.url)["last_change"]
            self.request("POST", self.url+"/undo-change", token=change["token"], password=PASSWORD)
            self.assertEqual(self.accounts(), before)

    def test_reject_invalid_or_closed(self):
        self.move(self.s, self.s, status=400)
        self.move(self.s, self.child, amount=0, status=400)
        self.move(self.s, self.child, month=3, status=400)
        self.move(self.s, db.reserve_id(self.conn, "tax"), status=400)
        self.move(self.s, self.create("Fond", "savings", None, "isk"), status=400)
        self.move(self.s, self.child)
        self.request("DELETE", f"accounts/{self.s}?year=2031")
        self.assertTrue(self.accounts()[self.s]["archived"])
        self.move(self.s, self.child, status=400)

    def test_transfer_protects_copy_and_is_not_copied(self):
        add(self.conn, 2031, 1, "bill", "Test", kr(43))
        self.move(self.s, self.child)
        dst = (2031, 3)
        planning.apply(self.conn, planning.preview(self.conn, (2031, 1), dst), batch="prov")
        self.assertEqual(self.accounts()[self.child]["actual_balance"], kr(400))
        self.move(self.child, self.s, month=3)
        self.assertIn("överföring", planning.undo_preview(self.conn, dst)["blocked"])
        self.assertEqual(planning.year_undo_preview(self.conn, dst)["months"], [])
        self.assertEqual(self.accounts()[self.child]["actual_balance"], 0)

    def test_archive_loan_readings(self):
        did = self.conn.execute("INSERT INTO debts(name,archived) VALUES('Prov',1)").lastrowid
        self.conn.execute("INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(?,2031,1,?)", (did, kr(500)))
        self.accounts()
        self.request("POST", f"debts/{did}/balances", 400, year=2031, month=2, balance=100, before=None)
        self.request("POST", f"debts/{did}/balances", year=2031, month=1, balance=0, before=kr(500))
        self.assertEqual(calc.debt_ledger(self.conn, did)["balance"], 0)

    def test_transfer_blocked_by_check_and_stale_check_by_transfer(self):
        a = self.accounts()[self.s]
        self.move(self.s, 1)
        self.request("POST", f"accounts/{self.s}/check", 409, year=2031, month=1, balance=0,
                     before=None, expected=kr(5000), revision=a["revision"])
        self.check(1, 0)
        t, = self.request("GET", "accounts?year=2031")["transfers"]
        self.request("DELETE", "transfers/" + t["id"], 409, revision=t["revision"])
        self.assertEqual(self.accounts()[1]["actual_balance"], 0)
        self.assertEqual(self.accounts()[self.s]["actual_balance"], kr(4600))

    def test_extra_archived_before_payroll_stays_extra(self):
        extra = self.create("Extra", "bank", 0)
        add(self.conn, 2031, 1, "net_salary", "Prov", kr(1000), paid=1)
        for aid in (extra, 1):
            self.accounts()
            self.request("PATCH", f"accounts/{aid}?year=2031", archived=True)
        self.request("GET", "accounts?year=2031&archive=1")
        self.request("PATCH", f"accounts/{extra}?year=2031", archived=False)
        self.assertTrue(self.accounts(2030)[1]["payroll"])
        row = self.accounts()[extra]
        self.assertFalse(row["payroll"])
        self.assertTrue(row["can_payroll"])
        self.assertEqual(row["actual_balance"], 0)
        self.request("POST", f"accounts/{extra}/payroll", year=2031, name="Extra")
        self.assertEqual(self.accounts()[extra]["actual_balance"], kr(1000))

    def test_goal_and_final_payment(self):
        self.assertIsNone(self.accounts()[self.s]["goal_progress"]["months"])
        add(self.conn, 2031, 2, "savings_transfer", "Buffert", kr(250), paid=1, account_id=self.s)
        self.assertEqual(self.accounts()[self.s]["goal_progress"],
                         dict(remaining=kr(751), monthly=kr(250), months=4, month=2))
        db.get_or_create_month(self.conn, 2031, 3)
        self.assertEqual(self.accounts()[self.s]["goal_progress"]["months"], 4)
        add(self.conn, 2031, 3, "savings_transfer", "Buffert", 0, account_id=self.s)
        self.assertIsNone(self.accounts()[self.s]["goal_progress"]["months"])
        self.conn.execute("UPDATE accounts SET opening=NULL WHERE id=?", (self.s,))
        self.assertIsNone(self.accounts()[self.s]["goal_progress"]["remaining"])
        did = self.conn.execute("INSERT INTO debts(name,opening,opening_year,opening_month) "
                                "VALUES('Prov',?,2031,1)", (kr(950),)).lastrowid
        for amount in (300, 400):
            add(self.conn, 2031, 1, "debt_payment", "Prov", kr(amount+40),
                amort=kr(amount), interest=kr(40), paid=1, debt_id=did)
        self.conn.execute("INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(?,2031,1,?)", (did, kr(210)))
        row = calc.load_month(self.conn, 2031, 1)[1][0]
        final, text, state = planning.loan_payment(self.conn, row, (2031, 2))
        self.assertEqual((state, final["budget"], final["amort"], final["interest"]),
                         ("final", kr(250), kr(210), kr(40)))
        self.assertIn("amortering", text)
        self.assertIn("ränta", text)
        self.assertEqual(calc.debt_ledger(self.conn, did)["balance"], kr(210))

    def test_schema3_protected_and_restorable(self):
        self.conn.execute("DROP TABLE account_transfers")
        self.conn.execute("UPDATE meta SET value='3' WHERE key='schema_version'")
        with patch("app.backup.create_backup", side_effect=OSError("Slut på plats")), self.assertRaises(OSError):
            db.init_db()
        self.assertEqual(self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0], "3")
        db.init_db()
        db.init_db()
        copy, = backup.list_backups()
        self.move(self.s, self.child)
        self.assertEqual(backup.restore_from_path(backup.backup_path(copy["name"]), preview=True)["copy"]["transfers"], 0)
        self.assertEqual(self.accounts()[self.child]["actual_balance"], kr(400))

    @unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
    def test_mobile_move_reconcile_archive(self):
        errors = []
        with test_ui.sync_playwright() as driver:
            browser = driver.chromium.launch()
            p = browser.new_page(viewport={"width": 320, "height": 780})
            p.set_default_timeout(5000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto(self.base + "/")
            p.get_by_label("Användarnamn").fill("testare")
            p.get_by_label("Lösenord").fill(PASSWORD)
            p.get_by_role("button", name="Logga in").click()
            p.locator("nav").wait_for()
            p.goto(self.base + "/#/konton/2031/1")
            p.get_by_role("button", name="Överför mellan konton").click()
            d = p.locator("dialog").first
            d.get_by_label("Från konto").select_option(str(self.s))
            d.get_by_label("Till konto").select_option(str(self.child))
            d.get_by_label("Belopp i kronor").fill("245,30")
            d.get_by_role("button", name="Spara överföring").click()
            p.get_by_role("button", name="Ångra överföring").wait_for()
            row = p.locator("tr").filter(has_text="Buffert")
            row.get_by_role("button", name="Stäm av saldo").click()
            amount = d.get_by_label("Avstämt slutsaldo")
            self.assertEqual(amount.input_value().replace("\u00a0",""), "4754,70")
            amount.fill("4700")
            test_ui.expect(d).to_contain_text("−54,70")
            d.get_by_role("button", name="Spara", exact=True).click()
            test_ui.expect(row).to_contain_text("4 700,00")
            row.get_by_role("button", name="Stäm av saldo").click()
            d.get_by_role("button", name="Ångra avstämning").click()
            p.locator("dialog").last.get_by_role("button", name="Ångra avstämning").click()
            test_ui.expect(row).to_contain_text("4 754,70")
            p.get_by_role("button", name="Ångra överföring").click()
            d.get_by_role("button", name="Ångra överföring").click()
            test_ui.expect(row).to_contain_text("5 000,00")
            row.get_by_role("button", name="Ändra").click()
            d.get_by_role("button", name="Arkivera").click()
            p.locator("dialog").last.get_by_role("button", name="Arkivera").click()
            p.get_by_text("Arkiverade konton och reserver", exact=False).first.click()
            p.get_by_role("button", name="Återaktivera Buffert").click()
            d.get_by_role("button", name="Återaktivera").click()
            test_ui.expect(row).to_contain_text("5 000,00")
            self.assertFalse(p.evaluate("document.documentElement.scrollWidth>innerWidth"))
            self.assertFalse(errors)
            browser.close()
