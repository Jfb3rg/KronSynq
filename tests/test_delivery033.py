"""Omprov med fiktiva värden för bokföring, årsbelopp, förnyelse och kopior."""

import unittest
from pathlib import Path
from types import SimpleNamespace

from app import backup, calc, db, server
from tests import test_ui
from tests.helpers import Client, PASSWORD, ServerMixin, TempDataMixin, kr
from tests.test_calc import add
from tests.test_excel_access import book, data


class Amounts(TempDataMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.tax = db.reserve_id(self.conn, "tax")
        self.conn.execute(
            "UPDATE accounts SET opening=? WHERE id=?", (kr(3000), self.tax)
        )

    def test_annual_tax_and_lenses(self):
        c = self.conn
        add(c, 2025, 1, "reserve_alloc", "Spara", kr(500), account_id=self.tax)
        add(
            c,
            2025,
            1,
            "reserve_payment",
            "Skatt",
            kr(1500),
            account_id=self.tax,
            payment_class="tax",
        )
        add(
            c,
            2025,
            2,
            "reserve_payment",
            "Skatt",
            kr(50),
            actual=kr(48),
            paid=1,
            account_id=self.tax,
        )
        add(
            c,
            2025,
            2,
            "reserve_payment",
            "Linser",
            kr(100),
            paid=1,
            account_id=self.tax,
        )
        d = calc.year_summary(c, 2025)
        for key, amount in [
            ("tax_actual", 48),
            ("lenses_actual", 100),
            ("tax_alloc_actual", 0),
            ("tax_alloc", 500),
        ]:
            self.assertEqual(d[key], kr(amount))
            self.assertEqual(sum(map(calc.eff, calc.drill(c, 2025, key))), kr(amount))
        self.assertFalse(calc.drill(c, 2025, "tax_actual", 1))
        c.execute("UPDATE items SET paid=1")
        d = calc.year_summary(c, 2025)
        self.assertEqual(d["tax_actual"], kr(1548))
        self.assertEqual(d["tax_alloc_actual"], kr(500))

    def test_booked_and_planned_balances(self):
        c = self.conn
        loan = c.execute(
            "INSERT INTO debts(name,opening) VALUES('Lån',2000000)"
        ).lastrowid
        save = c.execute(
            "INSERT INTO accounts(name,kind,opening) VALUES('Spar','savings',0)"
        ).lastrowid
        add(c, 2025, 1, "reserve_payment", "Skatt", kr(1500), account_id=self.tax)
        add(
            c,
            2025,
            1,
            "debt_payment",
            "Lån",
            kr(1000),
            debt_id=loan,
            amort=kr(800),
            interest=kr(200),
        )
        add(c, 2025, 1, "savings_transfer", "Barn", kr(500), account_id=save)
        add(
            c,
            2025,
            2,
            "savings_transfer",
            "Barn",
            kr(600),
            account_id=save,
            actual=kr(300),
            paid=1,
        )
        add(
            c,
            2026,
            1,
            "debt_payment",
            "Lån",
            kr(1000),
            debt_id=loan,
            amort=kr(800),
            interest=kr(200),
            paid=1,
        )

        def balances():
            out = calc.year_summary(c, 2025)["balances"]
            return {
                r["id"]: (r["actual_balance"], r["balance"]) for r in out["accounts"]
            }, out["debts"][0]

        acc, debt = balances()
        self.assertEqual(acc[self.tax], (kr(3000), kr(1500)))
        self.assertEqual(acc[save], (kr(300), kr(800)))
        self.assertEqual(
            (debt["actual_balance"], debt["balance"]), (kr(20000), kr(19200))
        )
        c.execute("UPDATE items SET paid=1")
        acc, debt = balances()
        self.assertEqual(acc[self.tax], (kr(1500), kr(1500)))
        self.assertEqual(acc[save], (kr(800), kr(800)))
        self.assertEqual(debt["actual_balance"], kr(19200))
        self.assertEqual(debt["actual_as_of"], "2025-01")
        c.execute(
            "INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(?,2025,2,1700000)",
            (loan,),
        )
        self.assertEqual(balances()[1]["actual_balance"], kr(17000))

    def test_other_bank_transfer(self):
        c = self.conn
        acc = c.execute(
            "INSERT INTO accounts(name,kind,opening) VALUES('Extra','bank',100000)"
        ).lastrowid
        add(c, 2025, 2, "savings_transfer", "Till konto", kr(500), account_id=acc)
        self.assertEqual(calc.account_ledger(c, acc)["actual_balance"], kr(1000))
        c.execute("UPDATE items SET paid=1")
        self.assertEqual(calc.account_ledger(c, acc)["actual_balance"], kr(1500))
        c.execute("UPDATE items SET actual=42000")
        self.assertEqual(calc.account_ledger(c, acc)["actual_balance"], kr(1420))

    def test_actual_split_and_check(self):
        c = self.conn
        loan = c.execute(
            "INSERT INTO debts(name,opening) VALUES('Lån',2000000)"
        ).lastrowid
        add(
            c,
            2025,
            1,
            "debt_payment",
            "Lån",
            kr(1000),
            debt_id=loan,
            amort=kr(800),
            interest=kr(200),
            actual=0,
        )
        add(
            c,
            2025,
            2,
            "debt_payment",
            "Lån",
            kr(1000),
            debt_id=loan,
            amort=kr(800),
            interest=kr(200),
            actual=kr(600),
            paid=1,
        )
        self.assertEqual(
            calc.debt_ledger(c, loan, (2025, 1))["actual_balance"], kr(20000)
        )
        self.assertIsNone(calc.debt_ledger(c, loan)["actual_balance"])
        c.execute(
            "INSERT INTO reserve_checks(account_id,year,month,balance) VALUES(?,2025,1,70000)",
            (self.tax,),
        )
        add(c, 2025, 2, "reserve_alloc", "Spara", kr(100), account_id=self.tax)
        led = calc.account_ledger(c, self.tax)
        self.assertEqual((led["actual_balance"], led["balance"]), (kr(700), kr(800)))
        self.assertEqual(led["actual_as_of"], "2025-01")

    def test_next_price_and_next_rate(self):
        c = self.conn
        c.execute(
            "INSERT INTO subscriptions(id,name,cycle,start_date) VALUES(1,'Film','month','2025-01-31')"
        )
        c.executemany(
            "INSERT INTO sub_prices(sub_id,amount,currency,valid_from) VALUES(1,?,'EUR',?)",
            [(1000, "2025-01-31"), (1400, "2025-02-01")],
        )
        c.executemany(
            "INSERT INTO fx_rates(currency,date,rate_micro) VALUES('EUR',?,?)",
            [("2025-01-01", 10000000), ("2025-02-28", 11000000)],
        )
        req = SimpleNamespace(
            conn=c, query={"today": "2025-02-12", "from": "2025-02-12"}
        )
        sub = server.list_subs(req)["subscriptions"][0]
        self.assertEqual(sub["current_sek"], kr(140))
        self.assertEqual(sub["next_sek"], kr(154))
        self.assertEqual(sub["next_sek"], server.sub_calendar(req)["events"][0]["sek"])

    def test_formula_terms(self):
        add(self.conn, 2025, 1, "bill", "Billån", kr(750), actual=kr(700))
        add(self.conn, 2025, 1, "savings_transfer", "Spara", kr(200), actual=0)
        add(self.conn, 2025, 1, "reserve_alloc", "Skatt", kr(300), account_id=self.tax)
        sm = calc.month_summary(self.conn, 2025, 1)[2]
        for k, v in [
            ("loans", 700),
            ("actual_bills", 700),
            ("savings", 0),
            ("tax", 300),
        ]:
            f = sm["formulas"][k]
            self.assertEqual(f["result"], kr(v))
            self.assertEqual(sum(t["amount"] for t in f["terms"]), kr(v))


class BackupApi(ServerMixin, unittest.TestCase):
    def test_delete_specific_backup(self):
        self.c.setup()
        backup.create_backup("bevara")
        name = backup.create_backup()
        path = "/api/backups/" + name
        copies = self.c.req("GET", "/api/backups")[1]["backups"]
        rev = next(b["revision"] for b in copies if b["name"] == name)
        body = dict(password=PASSWORD, revision=rev)
        self.assertEqual(Client(self.base).req("DELETE", path, body)[0], 401)
        self.assertEqual(self.c.req("DELETE", path, body, csrf=False)[0], 403)
        self.assertEqual(self.c.req("DELETE", path, dict(body, password="fel"))[0], 403)
        self.assertEqual(
            self.c.req("DELETE", path, dict(body, revision="gammal"))[0], 409
        )
        self.assertEqual(len(backup.list_backups()), 2)
        self.assertEqual(self.c.req("DELETE", path, body)[0], 200)
        self.assertEqual(self.c.req("DELETE", path, body)[0], 404)
        self.assertEqual(len(backup.list_backups()), 1)
        self.assertIn("bevara", backup.list_backups()[0]["name"])
        self.assertTrue(self.c.req("GET", "/api/state")[1]["logged_in"])

    def test_symlinks_and_changed_names(self):
        name = backup.create_backup()
        path = Path(backup.backup_path(name))
        rev = backup.list_backups()[0]["revision"]
        target = path.with_suffix(".annan")
        path.rename(target)
        path.symlink_to(target)
        self.assertEqual(backup.list_backups(), [])
        with self.assertRaises(FileNotFoundError):
            backup.delete_backup(name, rev)
        path.unlink()
        path.write_bytes(b"ny kopia")
        with self.assertRaises(ValueError):
            backup.delete_backup(name, rev)
        with self.assertRaises(ValueError):
            backup.delete_backup("../" + name, rev)
        self.assertTrue(path.is_file() and target.is_file())

    def test_no_sidecars_after_restore_and_delete(self):
        self.c.setup()
        name = backup.create_backup()
        path = Path(backup.backup_path(name))
        backup.restore_from_path(str(path))
        files = [Path(str(path) + suffix) for suffix in ("-shm", "-wal")]
        for f in files:
            f.touch()
        entry = next(b for b in backup.list_backups() if b["name"] == name)
        backup.delete_backup(name, entry["revision"])
        self.assertFalse(any(f.exists() for f in [path, *files]))
        self.assertEqual(len(backup.list_backups()), 1)

    def test_version_matches_image(self):
        version = self.c.req("GET", "/api/state")[1]["version"]
        self.assertIn(
            'image.version="' + version + '"',
            (Path(__file__).parents[1] / "Dockerfile").read_text(),
        )


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class Browser(unittest.TestCase):
    def setUp(self):
        self.ui = test_ui.UiTest()
        self.ui.setUp()
        self.addCleanup(self.ui.tearDown)
        self.p = self.ui.page(390, 860)
        self.p.set_default_timeout(6000)
        self.ui.setup_and_import(self.p)

    def tearDown(self):
        self.assertEqual(self.ui.errors, [])

    def go(self, path):
        self.p.goto(self.ui.base + "/#/" + path)

    def button(self, name):
        return self.p.get_by_role("button", name=name, exact=True)

    def test_backup_cancel_delete_last_and_version(self):
        p = self.p
        self.go("installningar")
        test_ui.expect(p.locator("#version")).to_have_text(server.VERSION)
        self.button("Skapa säkerhetskopia nu").click()
        self.button("Ta bort").click()
        dlg = p.locator("dialog")
        test_ui.expect(dlg).to_contain_text("sista kopian")
        test_ui.expect(dlg).to_contain_text(backup.list_backups()[0]["name"])
        self.button("Avbryt").click()
        self.assertEqual(len(backup.list_backups()), 1)
        p.set_viewport_size({"width": 320, "height": 800})
        self.assertTrue(
            p.locator(".backup-item").evaluate("e=>e.scrollWidth<=e.clientWidth")
        )
        test_ui.expect(p.locator("#toasts")).to_be_empty()
        test_ui.shot(p, "kopior-320.png")
        self.button("Ta bort").click()
        dlg.get_by_label("Bekräfta med lösenord").fill(PASSWORD)
        self.button("Ta bort permanent").click()
        test_ui.expect(p.get_by_text("Inga säkerhetskopior ännu.")).to_be_visible()
        self.assertEqual(backup.list_backups(), [])
        self.go("manad/2025/1")
        test_ui.expect(p.locator(".hero .tile").nth(1)).to_contain_text("14 500,00 kr")

    def test_compact_mode_and_amounts(self):
        p = self.p
        p.set_viewport_size({"width": 1440, "height": 900})
        self.go("manad/2025/1")
        test_ui.expect(p.locator("td.c-meth").first).to_be_hidden()
        self.button("Detaljerad").click()
        test_ui.expect(p.locator("td.c-meth").first).to_be_visible()
        self.button("Kompakt").click()
        self.button("Fäll ihop alla").click()
        p.reload()
        test_ui.expect(self.button("Detaljerad")).to_be_visible()
        test_ui.expect(p.locator(".bill-group details[open]")).to_have_count(0)
        self.button("Visa alla grupper").click()
        for w in [320, 390, 768, 1440]:
            p.set_viewport_size({"width": w, "height": 840})
            self.assertTrue(
                p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
            test_ui.shot(p, f"kompakt-test-{w}.png")
        test_ui.expect(p.locator("td.c-meth").first).to_be_hidden()
        self.button("Detaljerad").click()
        test_ui.expect(p.locator("td.c-meth").first).to_be_visible()
        for name in (
            "Varav lån",
            "Utfall räkningar",
            "Skattereserv och linser",
        ):
            self.button("Visa formel: " + name).click()
            test_ui.expect(p.locator("dialog .ftext")).to_contain_text(name)
            p.keyboard.press("Escape")

    def test_layout_with_folded_groups_and_settings(self):
        p = self.p
        p.set_viewport_size({"width": 1440, "height": 900})
        self.go("manad/2025/1")
        self.button("Fäll ihop alla").click()
        budget = p.get_by_label("Budget Hyra", exact=True)
        test_ui.expect(budget).to_be_hidden()
        self.button("Detaljerad").press("Enter")
        test_ui.expect(self.button("Detaljerad")).to_have_attribute("aria-pressed", "true")
        test_ui.expect(budget).to_be_visible()
        test_ui.expect(budget).to_be_editable()
        budget.fill("8765")
        with p.expect_response("**/api/items/*"):
            budget.press("Enter")
        p.reload()
        test_ui.expect(budget).to_have_value("8\u00a0765,00")
        test_ui.expect(self.button("Detaljerad")).to_have_attribute("aria-pressed", "true")
        self.button("Kompakt").click()
        test_ui.expect(budget).to_be_hidden()
        self.go("installningar")
        choice = p.get_by_role("combobox", name="Månadsvy")
        test_ui.expect(choice).to_have_value("compact")
        choice.select_option(label="Detaljerad")
        p.reload()
        test_ui.expect(choice).to_have_value("detail")
        self.go("manad/2025/1")
        test_ui.expect(budget).to_be_visible()
        test_ui.expect(self.button("Ändra Hyra")).to_be_visible()
        for width in (320, 390, 768, 1001, 1440):
            p.set_viewport_size(dict(width=width, height=870))
            for theme in ("light", "dark"):
                p.emulate_media(color_scheme=theme)
                if width <= 1000:
                    test_ui.expect(p.locator(".layout-choice")).to_be_hidden()
                    details = p.locator(".overview-grid")
                    if not details.evaluate("e=>e.open"):
                        details.locator("summary").click()
                else:
                    self.button("Kompakt").click()
                    test_ui.expect(self.button("Kompakt")).to_have_attribute("aria-pressed", "true")
                    self.button("Detaljerad").click()
                test_ui.expect(self.button("Ändra Hyra")).to_be_visible()
                test_ui.expect(p.get_by_label("Transport", exact=True)).to_be_visible()
                self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                self.assertTrue(p.locator(".payment-tools").evaluate("e => e.scrollWidth <= e.clientWidth"))
                test_ui.shot(p, f"redigera-{width}-{theme}.png")

    def test_change_layout_without_storage(self):
        p = self.p
        p.set_viewport_size(dict(width=1440, height=900))
        p.add_init_script("""Object.defineProperty(window, 'localStorage', {
            get() { throw new DOMException('Nekad', 'SecurityError'); }
        })""")
        self.go("manad/2025/1")
        p.reload()
        self.button("Fäll ihop alla").click()
        self.button("Detaljerad").click()
        test_ui.expect(self.button("Detaljerad")).to_have_attribute("aria-pressed", "true")
        self.button("Ändra Hyra").click()
        dialog = p.locator("dialog")
        dialog.get_by_label("Budget", exact=True).fill("8899")
        dialog.get_by_role("button", name="Spara", exact=True).click()
        test_ui.expect(dialog).to_have_count(0)
        test_ui.expect(self.button("Detaljerad")).to_have_attribute("aria-pressed", "true")
        self.button("Kompakt").click()
        test_ui.expect(self.button("Ändra Hyra")).to_be_hidden()
        self.button("Visa alla grupper").click()
        test_ui.expect(p.locator(".mlist li").filter(has_text="Hyra")).to_contain_text("8 899,00")
        p.reload()
        test_ui.expect(p.locator(".mlist li").filter(has_text="Hyra")).to_contain_text("8 899,00")

    def test_annual_drill(self):
        p = self.p
        self.go("ar/2025/2024")
        row = p.get_by_text("Faktisk skattekostnad", exact=True).locator("..")
        test_ui.expect(row.locator("button").first).to_have_text("0,00 kr")
        row.locator("button").first.click()
        test_ui.expect(p.locator("dialog")).to_contain_text("Inga poster")
        p.keyboard.press("Escape")
        self.ui.conn.execute("UPDATE items SET paid=1 WHERE kind='reserve_payment'")
        p.reload()
        test_ui.expect(row.locator("button").first).to_have_text("1 500,00 kr")
        row.locator("button").first.click()
        test_ui.expect(p.locator("dialog tbody")).to_contain_text("Fordonsskatt")
        test_ui.expect(p.locator("dialog tfoot")).to_contain_text("1 500,00 kr")

    def test_excel_paging_and_mapping(self):
        p = self.p
        wb = book(Blad2={f"X{n}": n for n in range(1, 5002)})
        for n in range(1, 305):
            wb["1"][f"Z{n}"] = "Notering"
        p.get_by_label("Välj Excel-fil").set_input_files(
            {
                "name": "prov.xlsx",
                "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "buffer": data(wb),
            }
        )
        self.button("Förhandsgranska").click()
        p.wait_for_selector("#imp-compare table")
        p.get_by_text("Kolumnmappning (valfritt)").click()
        p.get_by_label("Grupp i Excel").select_option("fixed")
        p.get_by_label("Belopp · kolumn").select_option("P")
        test_ui.expect(p.locator("#imp-compare")).to_have_count(0)
        p.locator(".mapping-fields input").fill("2–13, 16–32")
        p.get_by_label("Grupp i Excel").select_option("transport")
        p.locator(".mapping-fields input").fill("22")
        with p.expect_response("**/api/import/preview?*") as got:
            self.button("Förhandsgranska").click()
        self.assertEqual(got.value.json()["mapping"]["fixed"]["value"], "P")
        self.assertIn("%22row%22%3A22", got.value.url)
        self.button("Sista").click()
        test_ui.expect(p.get_by_text("1!Z304", exact=True)).to_be_visible()
        self.button("Importera").click()
        p.wait_for_selector("#imp-result:empty", state="attached")
        self.button("Blad2").first.click()
        p.locator("dialog").get_by_role("button", name="Sista", exact=True).click()
        self.button("Mappa X5001").click()
        test_ui.expect(
            p.get_by_role("dialog", name="Mappa cell manuellt")
        ).to_be_visible()
