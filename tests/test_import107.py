"""Ångrad import skyddar ändrade lån och städar bankroller. Import stoppar sparande till lönekontot.

Granskningen av 1.0.6, fynd 1, 5 och 8. Alla namn och belopp är påhittade.
"""
import json
import unittest

from app import calc, db, xlsx_import
from tests.helpers import ServerMixin, kr
from tests.test_excel_review import STOP, Base

YEARS = range(2020, 2036)


class Base107(Base):
    def report(self, batch):
        return json.loads(self.conn.execute("SELECT summary FROM import_batches WHERE id=?", (batch,)).fetchone()[0])["undo"]

    def older(self, batch, *keys):
        """Gör importen till en äldre import, där uppgifterna saknas i ögonblicksbilden."""
        snap = json.loads(self.conn.execute("SELECT snapshot FROM import_batches WHERE id=?", (batch,)).fetchone()[0])
        for key in keys:
            snap.pop(key)
        self.conn.execute("UPDATE import_batches SET snapshot=? WHERE id=?", (json.dumps(snap), batch))

    def clear(self):
        """Tom testdatabas inför återimport. Lönekontot och standardreserverna finns kvar."""
        for sql in ("DELETE FROM months", "DELETE FROM debts", "DELETE FROM accounts WHERE id>3"):
            self.conn.execute(sql)

    def meta(self):
        return dict(self.conn.execute("SELECT key,value FROM meta WHERE key LIKE 'secondary-bank-%' OR key LIKE "
                                      "'archived-accounts-%' OR key LIKE 'payroll-from-%'"))

    def put(self, key, value):
        self.conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, str(value)))

    def payroll(self):
        accounts = calc.accounts_by_id(self.conn)
        return {y: calc.payroll_id(self.conn, y, accounts) for y in YEARS}

    def table(self, name):
        return [dict(r) for r in self.conn.execute(f"SELECT * FROM {name} ORDER BY id")]


class ChangedLoans(Base107):
    """Fynd 1."""
    def load(self, balance=None):
        did = self.debt("Billån", balance)
        self.add("debt_payment", "Billån", kr(1000), debt_id=did, amort=kr(800), interest=kr(200))
        data = self.export()
        self.clear()
        batch, _ = self.commit(self.preview(data))
        loan, = self.table("debts")
        return batch, loan["id"]

    def change(self, did, **values):
        for key, value in values.items():
            self.conn.execute(f"UPDATE debts SET {key}=? WHERE id=?", (value, did))

    def test_every_own_detail_protects_the_loan(self):
        for values in (dict(opening=kr(20000), opening_year=2025, opening_month=1, note="Egen anteckning"),
                       dict(lender="Fiktiva banken"), dict(rate_bp=450), dict(name="Nytt namn"), dict(archived=1),
                       dict(kind="internal")):
            with self.subTest(values):
                self.clear()
                batch, did = self.load()
                self.change(did, **values)
                before = self.table("debts")
                self.undo(batch)
                self.assertEqual(self.table("debts"), before)
                self.assertEqual(self.table("items"), [], "själva betalningen var orörd")
                self.assertEqual(self.report(batch)["debts"], [
                    {"id": did, "name": before[0]["name"], "reason": "Lånet har ändrats efter importen."}])

    def test_untouched_loan_is_removed(self):
        for balance in (None, kr(20000)):
            with self.subTest(balance):
                self.clear()
                batch, _ = self.load(balance)
                self.undo(batch)
                self.assertEqual((self.table("debts"), self.report(batch)["debts"]), ([], []))

    def test_loan_with_other_links_is_kept_and_reported(self):
        batch, did = self.load()
        self.add("debt_payment", "Billån", kr(1000), year=2026, debt_id=did)
        self.undo(batch)
        self.assertEqual([d["id"] for d in self.table("debts")], [did])
        self.assertIn("används", self.report(batch)["debts"][0]["reason"])

    def test_older_import_keeps_loans_of_unknown_origin(self):
        for values in (dict(note="Egen anteckning"), dict(name="Nytt namn"), {}):
            with self.subTest(values):
                self.clear()
                batch, did = self.load()
                self.older(batch, "debt_rows")
                self.change(did, **values)
                before = self.table("debts")
                self.undo(batch)
                self.assertEqual(self.table("debts"), before)
                self.assertIn("äldre version", self.report(batch)["debts"][0]["reason"])

    def test_older_import_with_balance_is_verified_by_the_checksum(self):
        batch, did = self.load(kr(20000))
        self.older(batch, "debt_rows")
        self.change(did, note="Egen anteckning")
        before = list(self.conn.iterdump())
        with self.assertRaisesRegex(xlsx_import.ImportFailure, "ändrats efter importen"):
            self.undo(batch)
        self.assertEqual(list(self.conn.iterdump()), before)
        self.change(did, note="")
        self.undo(batch)
        self.assertEqual((self.table("debts"), self.report(batch)["debts"]), ([], []))

    def test_loan_removed_by_the_user_is_not_reported(self):
        batch, did = self.load()
        self.conn.execute("DELETE FROM debts WHERE id=?", (did,))
        self.undo(batch)
        self.assertEqual(self.report(batch)["debts"], [])


class BankRoles(Base107):
    """Fynd 8."""
    def load(self):
        aid = self.account("Extrakonto", "bank")
        self.add("savings_transfer", "Till extra", kr(500), account_id=aid)
        data = self.export()
        self.clear()
        batch, _ = self.commit(self.preview(data))
        new = max(a["id"] for a in self.table("accounts"))
        self.assertGreater(new, 3)
        return batch, new

    def test_account_without_original_values_is_kept(self):
        batch, aid = self.load()
        self.older(batch, "account_rows")
        self.conn.execute("UPDATE accounts SET note='Ny uppgift' WHERE id=?", (aid,))
        self.undo(batch)
        self.assertEqual(self.conn.execute("SELECT note FROM accounts WHERE id=?", (aid,)).fetchone()[0], "Ny uppgift")

    def test_role_disappears_with_the_account(self):
        before = self.payroll()
        batch, aid = self.load()
        self.put(f"secondary-bank-{aid}", "extra")
        self.put(f"archived-accounts-{aid}", 2024)  # kvar från ett ännu äldre konto
        other = {f"secondary-bank-{aid}0": "extra", f"archived-accounts-{aid}0": "2030", "payroll-from-2023": "1"}
        for key, value in other.items():
            self.put(key, value)
        self.undo(batch)
        self.assertEqual(self.meta(), other, "bara det borttagna kontots uppgifter städas")
        self.assertEqual(self.payroll(), before)
        # Samma nummer används igen. Kontot ska kunna bli lönekonto när det gamla är arkiverat.
        self.assertEqual(self.account("Nytt lönekonto", "bank"), aid)
        self.conn.execute("UPDATE accounts SET archived=1 WHERE id=1")
        self.put("archived-accounts-1", 2030)
        self.assertEqual(self.payroll(), {y: 1 if y < 2030 else aid for y in YEARS})

    def test_role_stays_with_an_account_that_is_kept(self):
        def used(aid):
            self.add("savings_transfer", "Egen", kr(50), year=2026, account_id=aid)

        def edited(aid):
            self.conn.execute("UPDATE accounts SET note='Egen' WHERE id=?", (aid,))
        for change in (used, edited):
            with self.subTest(change.__name__):
                self.clear()
                batch, aid = self.load()
                self.put(f"secondary-bank-{aid}", "extra")
                change(aid)
                before = self.payroll()
                self.undo(batch)
                self.assertEqual(self.meta(), {f"secondary-bank-{aid}": "extra"})
                self.assertEqual(self.payroll(), before)
                self.assertIn(aid, calc.accounts_by_id(self.conn))

    def test_account_chosen_as_payroll_is_kept(self):
        for key, value in (("secondary-bank-{}", "2030"), ("payroll-from-2030", "{}")):
            with self.subTest(key):
                self.clear()
                self.conn.execute("DELETE FROM meta WHERE key LIKE '%bank-%' OR key LIKE 'payroll-from-%'")
                batch, aid = self.load()
                self.put(key.format(aid), value.format(aid))
                before = self.payroll()
                self.assertEqual(before[2031], aid)
                self.undo(batch)
                self.assertEqual(self.payroll(), before)


class OwnSaving(Base107):
    """Fynd 5, importdelen."""
    def setUp(self):
        super().setUp()
        self.conn.execute("UPDATE accounts SET opening=?, opening_year=2030, opening_month=1 WHERE id=1", (kr(1000),))

    def old(self, year=2025):
        """En äldre rad där sparandet går till lönekontot."""
        return self.add("savings_transfer", "Sparande", kr(345), year=year, account_id=1)

    def balance(self, aid=1):
        return calc.account_ledger(self.conn, aid, (2030, 1))["balance"]

    def question(self, p):
        flag, = self.flags(p, "account_link")
        return flag, [o["value"] for o in flag["options"]]

    def flags(self, p, *types):
        return [f for f in p["flags"] if f["type"] in types]

    def test_payroll_needs_an_explicit_choice(self):
        self.old()
        saving = self.account("Buffert", "savings", opening=0, opening_year=2030, opening_month=1)
        p = self.preview(self.export(), 2030)
        flag, values = self.question(p)
        self.assertEqual((flag["default"], values), (STOP, [STOP, f"account:{saving}", "ignore", "none"]))
        self.assertIn("Sparandet går till lönekontot 'Lönekonto'", flag["text"])
        self.assertIn(flag["id"], p["months"][0]["proposal"]["planned"]["open"])
        self.stopped(p, "lönekontot 'Lönekonto'")
        self.stopped(p, "ändrats", {flag["id"]: "account:1"})

    def test_result_of_each_choice(self):
        self.old()
        saving = self.account("Buffert", "savings", opening=0, opening_year=2030, opening_month=1)
        for choice, count, payroll, saved in (("ignore", 0, 1000, 0), (f"account:{saving}", 1, 655, 345), ("none", 1, 655, 0)):
            with self.subTest(choice):
                p = self.preview(self.export(), 2030)
                flag, _ = self.question(p)
                decisions = {flag["id"]: choice}
                xlsx_import._attach_comparison(p, {**{f["id"]: f["default"] for f in p["flags"]}, **decisions})
                planned = p["months"][0]["proposal"]["planned"]
                batch, summary = self.commit(p, decisions)
                self.assertEqual((planned["open"], planned["total"], summary["items"]), ([], summary["items"], summary["items"]))
                self.assertEqual(len(self.items(2030, kind="savings_transfer")), count)
                self.assertEqual((self.balance(), self.balance(saving)), (kr(payroll), kr(saved)))
                self.undo(batch)

    def test_separate_bank_account_is_not_questioned(self):
        extra = self.account("Extrakonto", "bank", opening=0, opening_year=2030, opening_month=1)
        self.add("savings_transfer", "Till extra", kr(345), account_id=extra)
        p = self.preview(self.export(), 2030)
        self.assertFalse(self.flags(p, "account_link"))
        self.commit(p)
        self.assertEqual((self.balance(), self.balance(extra)), (kr(655), kr(345)))

    def test_existing_rows_are_never_changed(self):
        self.old()
        data = self.export()
        before = self.table("items"), self.table("months")
        self.commit(self.preview(data))
        self.commit(self.preview(data), strategy="merge")
        self.assertEqual((self.table("items"), self.table("months")), before)
        p = self.preview(data)
        flag, _ = self.question(p)
        accept = {f["id"]: "accept" for f in self.flags(p, "replace_links", "replace_loss")}
        self.stopped(p, "lönekontot", accept, "replace")
        batch, _ = self.commit(p, {**accept, flag["id"]: "ignore"}, "replace")
        self.assertFalse(self.items(kind="savings_transfer"))
        self.undo(batch)
        self.assertEqual((self.table("items"), self.table("months")), before)

    def test_new_account_never_becomes_payroll_for_its_own_saving(self):
        extra = self.account("Extrakonto", "bank")
        self.add("savings_transfer", "Till extra", kr(345), account_id=extra)
        data = self.export()
        self.conn.execute("DELETE FROM months")
        self.conn.execute("DELETE FROM accounts WHERE id=?", (extra,))
        self.conn.execute("UPDATE accounts SET archived=1 WHERE id=1")
        self.put("archived-accounts-1", 2030)
        p = self.preview(data, 2030)
        flag, values = self.question(p)
        self.assertEqual((flag["default"], values), (STOP, [STOP, "ignore", "none"]))
        self.assertIn("2030 saknar lönekonto", flag["text"])
        self.stopped(p, "saknar lönekonto")
        # Året innan finns lönekontot. Då är ett nytt extrakonto en verklig överföring.
        p = self.preview(data, 2029)
        self.assertEqual(self.question(p)[0]["default"], "new:Extrakonto")
        self.commit(p)
        self.assertEqual(calc.payroll_id(self.conn, 2029, calc.accounts_by_id(self.conn)), 1)

    def test_payroll_is_never_offered_for_another_name(self):
        self.old()
        data = self.export()
        self.conn.execute("UPDATE accounts SET name='Privatkonto' WHERE id=1")
        flag, values = self.question(self.preview(data, 2030))
        self.assertEqual(flag["default"], STOP)
        self.assertNotIn("account:1", values)
        self.assertIn("ignore", values)
        self.conn.execute("UPDATE accounts SET name='Lönekonto' WHERE id=1")
        self.account("Lönekonto", "bank")
        self.conn.execute("UPDATE items SET account_id=(SELECT MAX(id) FROM accounts)")
        self.assertFalse(self.flags(self.preview(self.export(), 2030), "account_link"), "numret pekar ut extrakontot")

    def test_payroll_changed_after_preview_stops(self):
        extra = self.account("Extrakonto", "bank")
        self.add("savings_transfer", "Till extra", kr(345), account_id=extra)
        p = self.preview(self.export(), 2030)
        self.assertFalse(self.flags(p, "account_link"))
        self.put("payroll-from-2030", extra)
        self.stopped(p, "ändrats")


class Api107(ServerMixin, Base107):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def call(self, method, path, body=None, **kw):
        return self.c.req(method, "/api/" + path, body, **kw)[:2]

    def test_orphan_role_from_an_older_undo(self):
        self.put("secondary-bank-4", "extra")
        self.put("payroll-from-2020", "1")
        self.put("archived-accounts-4", 2030)
        code, result = self.call("POST", "accounts", {"kind": "bank", "name": "Ny bank"})
        self.assertEqual(code, 200, result)
        self.assertEqual(self.meta(), {"payroll-from-2020": "1"})
        self.assertEqual(self.payroll()[2020], 1)

    def test_choice_and_undo_through_the_server(self):
        self.add("savings_transfer", "Sparande", kr(345), account_id=1)
        did = self.debt("Billån")
        self.add("debt_payment", "Billån", kr(1000), debt_id=did, amort=kr(800), interest=kr(200))
        data = self.export()
        self.clear()
        code, p = self.call("POST", "import/preview?year=2025", raw=data)
        self.assertEqual(code, 200, p)
        flag, = (f for f in p["flags"] if f["type"] == "account_link")
        body = {"token": p["token"], "decisions": {f["id"]: f["default"] for f in p["flags"] if f["options"]}}
        code, answer = self.call("POST", "import/commit", body)
        self.assertEqual(code, 400, answer)
        self.assertIn("lönekontot", answer["error"])
        body["decisions"][flag["id"]] = "account:1"
        self.assertEqual(self.call("POST", "import/commit", body)[0], 400)
        self.assertEqual(self.table("items"), [])
        body["decisions"][flag["id"]] = "ignore"
        code, answer = self.call("POST", "import/commit", body)
        self.assertEqual(code, 200, answer)
        self.conn.execute("UPDATE debts SET note='Egen anteckning'")
        code, got = self.call("POST", f"imports/{answer['batch']}/undo", {})
        self.assertEqual(code, 200, got)
        self.assertEqual([d["name"] for d in got["imports"][0]["summary"]["undo"]["debts"]], ["Billån"])
        self.assertEqual(self.table("debts")[0]["note"], "Egen anteckning")


if __name__ == "__main__":
    unittest.main()
