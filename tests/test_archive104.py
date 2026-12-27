"""Arkiverade konton och lån: skydd mot nya kopplingar, bevarad historik och återaktivering."""
import unittest

from app import calc, db, planning
from tests.helpers import ServerMixin, kr
from tests.test_calc import add


class ArchiveBase(ServerMixin, unittest.TestCase):
    """Reserv, sparkonto och lån har poster 2032 och arkiveras från och med 2033."""

    def setUp(self):
        super().setUp()
        self.c.setup()
        self.tax = db.reserve_id(self.conn, "tax")

    def call(self, verb, path, status=200, **values):
        code, result, _ = self.c.req(verb, "/api/" + path, values or None)
        self.assertEqual(code, status, result if code != status else "")
        return result

    def account(self, name, kind="savings", **values):
        fields = dict(name=name, kind=kind, **values)
        return self.conn.execute(f"INSERT INTO accounts({','.join(fields)}) VALUES({','.join('?' * len(fields))})",
                                 list(fields.values())).lastrowid

    def debt(self, name="Provlån"):
        return self.conn.execute("INSERT INTO debts(name,opening,opening_year,opening_month) "
                                 "VALUES(?,?,2032,1)", (name, kr(9000))).lastrowid

    def listed(self, year, archive=False):
        rows = self.call("GET", f"accounts?year={year}" + ("&archive=1" if archive else ""))["accounts"]
        return {a["id"]: a for a in rows}

    def archive(self, aid, year=2033, table="accounts"):
        self.call("GET", f"accounts?year={year}&archive=1")
        return self.call("DELETE", f"{table}/{aid}?year={year}")

    def reactivate(self, aid, year=2033, table="accounts"):
        self.call("GET", f"accounts?year={year}&archive=1")
        return self.call("PATCH", f"{table}/{aid}?year={year}&archive=1", archived=False)

    def seen(self, iid, action, period):
        """Läs månaden och skicka radens version även till underadressen."""
        self.call("GET", f"month/{period}")
        self.c.item_versions[f"/api/items/{iid}/{action}"] = self.c.item_versions[f"/api/items/{iid}"]
        return f"items/{iid}/{action}"

    def rows(self, year):
        return db.rows(self.conn.execute("SELECT i.* FROM items i JOIN months m ON m.id=i.month_id "
                                         "WHERE m.year=? ORDER BY i.id", (year,)))


class NewLinks(ArchiveBase):
    def setUp(self):
        super().setUp()
        self.saving = self.account("Buffert", opening=kr(70), opening_year=2032, opening_month=1)
        self.loan = self.debt()
        self.row = add(self.conn, 2033, 1, "reserve_alloc", "Skatt", kr(500), account_id=self.tax, series_key="skatt")
        for aid in (self.tax, self.saving):
            self.archive(aid)
        self.archive(self.loan, table="debts")

    def test_export_preserves_original_tax_cell_before_archive(self):
        from io import BytesIO
        from openpyxl import load_workbook
        from app import xlsx_export

        add(self.conn, 2032, 1, "reserve_alloc", "Skatt", kr(500), account_id=self.tax)
        new = self.account("Ny reserv", "reserve", purpose="tax")
        add(self.conn, 2033, 1, "reserve_alloc", "Ny skatt", kr(200), account_id=new)
        for year, amount in ((2032, 500), (2033, 200)):
            book = load_workbook(BytesIO(xlsx_export.build(self.conn, year)))
            self.assertEqual(book["1"]["C23"].value, amount)
            self.assertEqual(bool(book["1"]["C25"].value), year == 2033)
            book.close()

    def links(self):
        return [("reserve_alloc", dict(account_id=self.tax)), ("reserve_payment", dict(account_id=self.tax)),
                ("savings_transfer", dict(account_id=self.saving)), ("bill", dict(account_id=self.tax)),
                ("debt_payment", dict(debt_id=self.loan, amort=kr(100), interest=0))]

    def test_new_rows_are_stopped_without_side_effects(self):
        before = self.rows(2033)
        for kind, link in self.links():
            with self.subTest(kind=kind):
                error = self.call("POST", "items", 400, year=2033, month=2, kind=kind, budget=kr(100), **link)
                self.assertIn("ktiv", error["error"])
        self.assertEqual(before, self.rows(2033))
        self.assertIsNone(self.conn.execute("SELECT 1 FROM months WHERE year=2033 AND month=2").fetchone())

    def test_year_before_archive_is_still_open(self):
        for kind, link in self.links():
            with self.subTest(kind=kind):
                self.call("POST", "items", year=2032, month=5, kind=kind, budget=kr(100), **link)

    def test_existing_row_keeps_its_link_but_cannot_move_into_archive(self):
        other = self.account("Semester", "reserve", purpose="other:Resa")
        path = f"items/{self.row}"
        self.call("GET", "month/2033/1")
        self.call("PATCH", path, budget=kr(450), paid=True, account_id=self.tax, kind="reserve_alloc")
        self.assertEqual(self.rows(2033)[0]["budget"], kr(450))
        error = self.call("PATCH", path, 400, kind="reserve_payment")
        self.assertIn("arkiverad 2033", error["error"])
        self.call("PATCH", path, account_id=other)
        self.call("PATCH", path, 400, account_id=self.tax)
        self.assertEqual(self.rows(2033)[0]["account_id"], other)

    def test_existing_loan_payment(self):
        active = self.debt("Annat lån")
        iid = add(self.conn, 2033, 1, "debt_payment", "Lån", kr(100), amort=kr(100), debt_id=self.loan)
        self.call("GET", "month/2033/1")
        self.call("PATCH", f"items/{iid}", amort=kr(120), interest=kr(5), debt_id=self.loan)
        self.assertEqual(self.rows(2033)[-1]["budget"], kr(125))
        self.call("PATCH", f"items/{iid}", debt_id=active)
        self.assertIn("Provlån är arkiverat", self.call("PATCH", f"items/{iid}", 400, debt_id=self.loan)["error"])
        # Att lämna lånebetalningen tar bort kopplingen och ska alltid gå.
        self.call("PATCH", f"items/{iid}", kind="bill")
        self.assertIsNone(self.rows(2033)[-1]["debt_id"])

    def test_quick_field_for_tax(self):
        month = self.call("GET", "month/2033/1")
        self.assertTrue(next(a for a in month["accounts"] if a["id"] == self.tax)["archived"])
        path = "month/2033/1/allocation"
        item = month["items"][0]
        self.call("POST", path, account_id=self.tax, amount=kr(300), item_id=item["id"], before=kr(500),
                  revision=item["revision"])
        add(self.conn, 2033, 2, "reserve_payment", "Skatt", kr(90), account_id=self.tax)
        before = self.rows(2033)
        error = self.call("POST", "month/2033/2/allocation", 400, account_id=self.tax, amount=kr(300))
        self.assertIn("återaktivera", error["error"])
        self.assertEqual(before, self.rows(2033))
        self.reactivate(self.tax)
        self.call("POST", "month/2033/2/allocation", account_id=self.tax, amount=kr(300))

    def test_shortage_cannot_be_covered_in_archive(self):
        self.conn.execute("UPDATE accounts SET opening=0,opening_year=2033,opening_month=1 WHERE id=?", (self.tax,))
        iid = add(self.conn, 2033, 1, "reserve_payment", "Skatt", kr(700), account_id=self.tax, paid=1)
        error = self.call("POST", self.seen(iid, "cover-shortage", "2033/1"), 400, shortage=kr(200))
        self.assertIn("arkiverad 2033", error["error"])
        self.assertEqual(len(self.rows(2033)), 2)
        self.reactivate(self.tax)
        self.call("POST", self.seen(iid, "cover-shortage", "2033/1"), shortage=kr(200))
        self.assertEqual(len(self.rows(2033)), 3)

    def test_forward_change_skips_archived_years(self):
        for year, month in ((2032, 11), (2032, 12), (2033, 2)):
            add(self.conn, year, month, "reserve_alloc", "Skatt", kr(500), account_id=self.tax, series_key="skatt")
        iid = self.rows(2032)[0]["id"]
        plan = self.call("POST", self.seen(iid, "forward-preview", "2032/11"), budget=kr(600))
        self.assertEqual([m["reason"] for m in plan["months"]],
                         [None, "Arkiverat konto eller lån", "Arkiverat konto eller lån"])
        self.call("PATCH", f"items/{iid}", budget=kr(600), forward_revision=plan["revision"])
        self.assertEqual([i["budget"] for i in self.rows(2032)], [kr(600)] * 2)
        self.assertEqual({i["budget"] for i in self.rows(2033)}, {kr(500)})

    def test_undo_history(self):
        self.call("GET", "month/2033/1")
        token = self.call("DELETE", f"items/{self.row}")["last_change"]["token"]
        # Raden låg redan på den arkiverade reserven och får komma tillbaka.
        self.call("POST", "month/2033/1/undo-change", token=token)
        self.assertEqual(self.rows(2033)[0]["account_id"], self.tax)
        self.reactivate(self.tax)
        self.call("GET", "month/2033/1")
        token = self.call("DELETE", f"items/{self.row}")["last_change"]["token"]
        self.archive(self.tax)
        self.call("POST", "month/2033/1/undo-change", 409, token=token)
        self.assertFalse(self.rows(2033))


class Copying(ArchiveBase):
    def setUp(self):
        super().setUp()
        self.loan = self.debt()
        self.extra = [self.account(f"Reserv {n}", "reserve", purpose="other") for n in range(4)]
        add(self.conn, 2032, 12, "net_salary", "Lön", kr(32000), series_key="lon")
        add(self.conn, 2032, 12, "bill", "Hyra", kr(9000), series_key="hyra")
        add(self.conn, 2032, 12, "debt_payment", "Lån", kr(100), amort=kr(100), interest=0,
            debt_id=self.loan, series_key="lan")
        for aid in [self.tax, *self.extra]:
            add(self.conn, 2032, 12, "reserve_alloc", f"Till {aid}", kr(50), account_id=aid, series_key=f"r{aid}")

    def archive_all(self):
        for aid in [self.tax, *self.extra]:
            self.archive(aid)
        self.archive(self.loan, table="debts")

    def test_month_year_and_selected_copy(self):
        self.archive_all()
        chosen = [i["id"] for i in self.rows(2032)]
        source = dict(year=2032, month=12)
        for mode, extra in (("full", {}), ("recurring", {}), ("select", {"selected": chosen})):
            plan = self.call("POST", "month/2033/1/preview", mode=mode, **source, **extra)
            self.assertEqual({r["label"] for r in plan["rows"]}, {"Lön", "Hyra"}, mode)
            self.assertEqual(sum("arkiverad" in n for n in plan["notes"]), 6, mode)
        plan = self.call("POST", "month/2032/12/copy-year/preview")
        self.call("POST", "month/2032/12/copy-year/apply", revision=plan["revision"])
        self.assertEqual(len(self.rows(2033)), 24)
        self.assertFalse([i for i in self.rows(2033) if i["account_id"] or i["debt_id"]])

    def test_archive_after_preview_requires_new_review(self):
        body = dict(mode="full", year=2032, month=12)
        month = self.call("POST", "month/2033/1/preview", **body)
        year = self.call("POST", "month/2032/12/copy-year/preview")
        self.archive(self.tax)
        self.call("POST", "month/2033/1/apply", 409, revision=month["revision"], **body)
        self.call("POST", "month/2032/12/copy-year/apply", 409, revision=year["revision"])
        self.assertFalse(self.rows(2033))

    def test_finished_copy_is_not_reported_as_partial(self):
        self.archive_all()
        body = dict(mode="full", year=2032, month=12)
        plan = self.call("POST", "month/2033/1/preview", **body)
        self.call("POST", "month/2033/1/apply", revision=plan["revision"], **body)
        january, february = planning.forecast(self.conn, 2033)[:2]
        self.assertFalse(january["partial"])
        self.assertEqual((february["basis"], february["warnings"]), (dict(year=2033, month=1, partial=[]), []))
        self.assertEqual(february["bills"], kr(9000))
        self.assertFalse(planning.preview_year(self.conn, (2032, 12))[0]["months"][0]["partial"])
        # En verklig lucka ska fortfarande visas.
        self.conn.execute("DELETE FROM items WHERE label='Hyra' AND month_id IN (SELECT id FROM months WHERE year=2033)")
        self.assertTrue(planning.forecast(self.conn, 2033)[0]["partial"])

    def test_copy_includes_link_after_reactivation(self):
        self.archive_all()
        self.reactivate(self.tax)
        self.reactivate(self.loan, table="debts")
        plan = self.call("POST", "month/2033/1/preview", mode="full", year=2032, month=12)
        self.assertEqual({r["account_id"] for r in plan["rows"]} - {None}, {self.tax})
        self.assertEqual({r["debt_id"] for r in plan["rows"]} - {None}, {self.loan})


class Reactivation(ArchiveBase):
    def test_archive_listing(self):
        quiet = self.account("Sparat", opening=kr(800), opening_year=2032, opening_month=1)
        later = self.account("Senare", "reserve", purpose="other", opening=0, opening_year=2036, opening_month=1)
        self.archive(quiet)
        self.archive(later, 2036)
        self.assertNotIn(quiet, self.listed(2033))
        self.assertNotIn(later, self.listed(2033))
        rows = self.listed(2033, archive=True)
        for aid in (quiet, later):
            self.assertTrue(rows[aid]["archived"] and rows[aid]["archive_only"])
        self.assertEqual(rows[quiet]["actual_balance"], kr(800))
        self.assertEqual([rows[1]["archived"], rows[1]["archive_only"]], [False, False])
        # Året före arkiveringen är kontot fortfarande en del av historiken.
        old = self.listed(2032, archive=True)[quiet]
        self.assertEqual([old["archived"], old["archive_only"]], [False, False])
        self.assertEqual(self.listed(2032)[quiet]["actual_balance"], kr(800))

    def test_reactivate_from_archive(self):
        aid = self.account("Sparat", opening=kr(800), opening_year=2032, opening_month=1)
        self.archive(aid)
        self.call("POST", "items", 400, year=2033, month=1, kind="savings_transfer", budget=kr(20), account_id=aid)
        result = self.reactivate(aid)
        row = next(a for a in result["accounts"] if a["id"] == aid)
        self.assertEqual([row["archived"], row["archive_only"], row["actual_balance"]], [False, False, kr(800)])
        self.assertIsNone(self.conn.execute("SELECT 1 FROM meta WHERE key=?", (f"archived-accounts-{aid}",)).fetchone())
        self.call("POST", "items", year=2033, month=1, kind="savings_transfer", budget=kr(20), account_id=aid)

    def test_stale_tab_cannot_reactivate(self):
        aid = self.account("Sparat", opening=0, opening_year=2032, opening_month=1)
        self.archive(aid)
        self.call("GET", "accounts?year=2033&archive=1")
        self.conn.execute("UPDATE accounts SET note='Ändrat' WHERE id=?", (aid,))
        self.call("PATCH", f"accounts/{aid}?year=2033", 409, archived=False)

    def test_repeated_archive_never_reopens_years(self):
        aid = self.account("Sparat", opening=0, opening_year=2030, opening_month=1)
        loan = self.debt()
        for table, key in (("accounts", aid), ("debts", loan)):
            name = f"archived-{table}-{key}"
            for year, expected in ((2033, "2033"), (2035, "2033"), (2032, "2032")):
                self.archive(key, year, table)
                self.assertEqual(self.conn.execute("SELECT value FROM meta WHERE key=?", (name,)).fetchone()[0], expected)
            # Äldre arkiv saknar årtal och gäller alla år.
            self.conn.execute("DELETE FROM meta WHERE key=?", (name,))
            self.archive(key, 2035, table)
            self.assertIsNone(self.conn.execute("SELECT 1 FROM meta WHERE key=?", (name,)).fetchone())

    def test_own_transfer_is_history(self):
        a, b = self.account("Ett"), self.account("Två")
        add(self.conn, 2033, 1, "bill", "Prov", 0)
        self.conn.execute("INSERT INTO account_transfers VALUES('prov',2033,1,?,?,100)", (a, b))
        self.archive(a)
        self.assertTrue(self.listed(2033)[a]["archived"])
        self.assertNotIn(a, self.listed(2034))


class Payroll(ArchiveBase):
    def setUp(self):
        super().setUp()
        for year in (2032, 2033, 2034):
            add(self.conn, year, 1, "net_salary", "Lön", kr(1000), paid=1)
        self.conn.execute("UPDATE accounts SET opening=0,opening_year=2032,opening_month=1 WHERE id=1")

    def bank(self, name, year):
        return self.account(name, "bank", opening=0, opening_year=year, opening_month=1)

    def roles(self, first=2031, last=2036):
        accounts = calc.accounts_by_id(self.conn)
        return [calc.payroll_id(self.conn, y, accounts) for y in range(first, last + 1)]

    def test_replacement_keeps_its_years(self):
        self.archive(1)
        new = self.bank("Ny bank", 2033)
        before, balance = self.roles(), calc.account_ledger(self.conn, new, (2034, 12))["actual_balance"]
        self.assertEqual(before, [1, 1, new, new, new, new])
        self.reactivate(1)
        self.assertEqual(self.roles(), before)
        self.assertEqual(calc.account_ledger(self.conn, new, (2034, 12))["actual_balance"], balance)
        self.assertEqual(calc.account_ledger(self.conn, 1, (2034, 12))["actual_balance"], kr(1000))

    def test_legacy_payroll_without_archive_year_or_replacement(self):
        self.conn.execute("UPDATE accounts SET archived=1 WHERE id=1")
        self.assertEqual(self.roles(), [None] * 6)
        self.reactivate(1)
        self.assertEqual(self.roles(), [1] * 6)
        self.assertEqual(calc.account_ledger(self.conn, 1, (2034, 12))["actual_balance"], kr(3000))

    def test_only_payroll_account_gets_role_back(self):
        extra = self.bank("Extra", 2032)
        self.archive(1)
        self.assertEqual(self.roles()[2:], [None] * 4)
        self.reactivate(1)
        self.assertEqual(self.roles(), [1] * 6)
        self.assertNotIn(extra, self.roles())

    def test_back_and_forth(self):
        extra = self.bank("Extra", 2032)
        self.archive(1)
        self.call("POST", f"accounts/{extra}/payroll", year=2033, name="Extra")
        self.reactivate(1)
        self.assertEqual(self.roles(), [1, 1, extra, extra, extra, extra])
        self.archive(extra, 2034)
        self.assertEqual(self.roles(), [1, 1, extra, 1, 1, 1])
        self.bank("Tredje", 2034)
        self.reactivate(extra, 2035)
        self.assertEqual(self.roles(), [1, 1, extra, 1, 1, 1])

    def test_archive_without_year_does_not_take_over_older_years(self):
        self.conn.execute("UPDATE accounts SET archived=1 WHERE id=1")
        new = self.bank("Ny bank", 2032)
        self.assertEqual(self.roles(), [new] * 6)
        self.reactivate(1)
        self.assertEqual(self.roles(), [new] * 6)

    def test_former_payroll_is_never_deleted(self):
        self.conn.execute("UPDATE accounts SET opening=NULL,opening_year=NULL,opening_month=NULL WHERE id=1")
        self.archive(1)
        new = self.bank("Ny bank", 2033)
        self.archive(1, 2034)
        self.reactivate(1)
        self.archive(1, 2035)
        self.assertEqual(self.roles(), [1, 1, new, new, new, new])

    def test_deleted_number_leaves_no_role_behind(self):
        aid = self.account("Tillfälligt", "bank")
        self.conn.execute("INSERT INTO meta VALUES(?,'extra')", (f"secondary-bank-{aid}",))
        self.archive(aid)
        self.assertFalse(self.conn.execute("SELECT 1 FROM meta WHERE key LIKE ?", (f"%-{aid}",)).fetchone())
        self.assertEqual(self.roles(), [1] * 6)


if __name__ == "__main__":
    unittest.main()
