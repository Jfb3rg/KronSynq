"""Fiktiva prov för samtidiga ändringar, avstämning och webbläsarens sparbesked."""

import unittest

from app import db
from tests import test_ui
from tests.helpers import ServerMixin, kr


class Changes(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.tax = db.reserve_id(self.conn, "tax")

    def request(self, method, path, status=200, headers=None, **body):
        code, result, _ = self.c.req(
            method, "/api/" + path, body or None, headers=headers
        )
        self.assertEqual(code, status, result)
        return result

    def payment(self, name):
        return self.request(
            "POST",
            "items",
            year=2031,
            month=3,
            kind="reserve_payment",
            account_id=self.tax,
            label=name,
            budget=kr(750),
            paid=True,
            payment_class="tax",
        )

    def test_stale_writes_and_reused_id(self):
        first = self.request(
            "POST", "items", year=2031, month=1, label="El", budget=kr(300)
        )
        path = "items/" + str(first["item_id"])
        old = {"If-Match": '"' + first["items"][0]["revision"] + '"'}
        self.request("PATCH", path, paid=True)
        self.request("PATCH", path, 409, old, note="Gammal flik")
        self.request("DELETE", path, 409, old)
        self.request("DELETE", path)
        second = self.request(
            "POST", "items", year=2031, month=2, label="Hyra", budget=kr(8000)
        )
        self.assertEqual(second["item_id"], first["item_id"])
        self.request("PATCH", path, 409, old, paid=True)
        self.request("DELETE", path, 409, old)
        self.request("PATCH", path, 409, {"If-Match": ""}, paid=True)
        self.assertEqual(self.request("GET", "month/2031/2")["items"], second["items"])

    def test_month_field_before(self):
        self.request("PATCH", "month/2031/3", gross=100, before={"gross": 0})
        self.request("PATCH", "month/2031/3", 409, gross=200, before={"gross": 0})
        d = self.request("PATCH", "month/2031/3", note="Ny", before={"note": ""})
        self.assertEqual(d["data"]["gross"], 100)

    def test_payment_class_reopens_existing_month(self):
        d = self.payment("Reserv")
        self.conn.execute("DROP TRIGGER status_payment_class")
        db.init_db()
        status, _, _ = self.c.req(
            "POST",
            "/api/month/2031/3/status",
            dict(revision=d["status_revision"], status="done"),
        )
        self.assertEqual(status, 200)
        d = self.request("PATCH", "items/" + str(d["item_id"]), payment_class="lenses")
        self.assertEqual(d["month_states"][2], "started")
        self.assertEqual(self.request("GET", "year/2031")["lenses_actual"], kr(750))

    def test_check_blocks_coverage_and_second_attempt(self):
        self.request("GET", "accounts?year=2031")
        self.request(
            "PATCH",
            f"accounts/{self.tax}",
            opening=0,
            opening_year=2031,
            opening_month=3,
        )
        self.payment("Skatt")
        d = self.payment("Linser")
        item = d["items"][0]
        path = f"items/{item['id']}/cover-shortage"
        headers = {"If-Match": '"' + item["revision"] + '"'}
        check = f"accounts/{self.tax}/check"
        self.request("POST", check, year=2031, month=3, balance=-kr(1500))
        self.request("POST", check, 409, year=2031, month=3, balance=None, before=None)
        for _ in range(2):
            self.request("POST", path, 409, headers, shortage=kr(1500))
        self.assertEqual(
            self.request("GET", "month/2031/3")["summary"]["disposable"], 0
        )
        self.request("POST", check, year=2031, month=3, balance=None)
        self.request("POST", path, 409, headers, shortage=kr(750))
        d = self.request("POST", path, 200, headers, shortage=kr(1500))
        self.assertEqual(d["summary"]["disposable"], -kr(1500))
        self.request("POST", path, 409, headers, shortage=kr(1500))
        d = self.request("POST", "month/2031/4")
        a = next(a for a in d["accounts"] if a["id"] == self.tax)
        self.assertEqual(a["overview"]["current"]["opening"], 0)

    def test_export_warning_header(self):
        self.request("POST", "items", 400, year=2031, month=1, label="El\vnät", budget=300)
        # En äldre databas kan redan innehålla styrtecken.
        d = self.request("POST", "items", year=2031, month=1, label="Elnät", budget=300)
        self.conn.execute("UPDATE items SET label=? WHERE id=?", ("El\vnät", d["item_id"]))
        status, content, headers = self.c.req("GET", "/api/export/2031.xlsx")
        self.assertEqual(status, 200)
        self.assertTrue(content.startswith(b"PK"))
        self.assertEqual(headers["X-KronSynq-Export-Warning"], "1")

    def test_wrong_base_does_not_change_rates(self):
        from unittest.mock import patch
        from app import server

        self.request(
            "PATCH",
            "settings",
            _before=self.request("GET", "settings")["settings"],
            fx_auto_enabled=True,
            fx_auto_url="https://kurs.example/latest",
        )
        mock_rates = {
            "base": "EUR",
            "date": "2026-03-01",
            "rates": {"USD": 1.08, "SEK": 11.3},
        }
        with patch.object(server, "AUTO_FX_FETCHER", return_value=mock_rates):
            self.request("POST", "fx/auto", 502)
        self.assertEqual(
            self.conn.execute("SELECT count(*) FROM fx_rates").fetchone()[0], 0
        )

    def test_no_inconsistent_loan_budget(self):
        d = self.request(
            "POST",
            "items",
            year=2031,
            month=1,
            kind="debt_payment",
            amort=800,
            interest=200,
        )
        path = "items/" + str(d["item_id"])
        self.request("PATCH", path, 400, budget=3000)
        self.assertEqual(
            self.request("PATCH", path, interest=250)["items"][0]["budget"], 1050
        )


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class Browser(unittest.TestCase):
    def setUp(self):
        self.ui = test_ui.UiTest()
        self.ui.setUp()
        self.addCleanup(self.ui.tearDown)
        self.p = self.ui.page(1440, 900)
        self.p.set_default_timeout(7000)
        self.ui.setup_and_import(self.p)
        self.url = self.ui.base + "/#/manad/2025/1"
        self.p.goto(self.url)
        test_ui.expect(self.p.locator("h1.label")).to_have_text("Januari 2025")

    def test_two_tabs_and_mobile(self):
        p = self.p
        q = p.context.new_page()
        q.goto(self.url)
        q.get_by_role("button", name="Ändra Hyra").click()
        q.locator("dialog textarea").fill("Enbart anteckning")
        with p.expect_response("**/api/items/*"):
            p.get_by_role("checkbox", name="Betald: Hyra").check()
        with p.expect_response("**/api/items/*"):
            field = p.get_by_label("Budget Hyra", exact=True)
            field.fill("8700")
            field.press("Tab")
        p.set_viewport_size({"width": 390, "height": 844})
        test_ui.expect(p.get_by_role("checkbox", name="Betald: Hyra")).to_be_checked()
        test_ui.expect(p.locator(".mlist li").filter(has_text="Hyra")).to_contain_text(
            "8 700,00"
        )
        with q.expect_response("**/api/items/*") as saved:
            q.get_by_role("button", name="Spara", exact=True).click()
        self.assertEqual(saved.value.status, 409)
        self.assertEqual(
            saved.value.request.post_data_json, {"note": "Enbart anteckning"}
        )
        test_ui.expect(q.locator(".dialog-error")).to_contain_text("Ladda om")
        p.reload()
        test_ui.expect(p.get_by_role("checkbox", name="Betald: Hyra")).to_be_checked()
        test_ui.expect(p.locator(".mlist li").filter(has_text="Hyra")).to_contain_text(
            "8 700,00"
        )

    def test_failed_edit_restores_row_and_card(self):
        p = self.p
        p.route(
            "**/api/items/*",
            lambda route: route.fulfill(
                status=503, content_type="application/json", body='{"error":"Provfel"}'
            ),
        )
        field = p.get_by_label("Budget Hyra", exact=True)
        before = field.input_value()
        field.fill("8700")
        field.press("Tab")
        test_ui.expect(field).to_have_value(before)
        for width in (1440, 390):
            p.set_viewport_size({"width": width, "height": 844})
            box = p.get_by_role("checkbox", name="Betald: Hyra")
            with p.expect_response("**/api/items/*"):
                box.click()
            test_ui.expect(box).not_to_be_checked()
            test_ui.expect(box).to_be_enabled()

    def test_income_link_theme_and_backup(self):
        p = self.p
        p.goto(self.ui.base + "/#/ar/2025")
        p.locator(".year-table tbody tr").first.locator("td.cell").first.click()
        p.locator("dialog tbody tr").first.click()
        test_ui.expect(p).to_have_url(self.ui.base + "/#/inkomster/2025/1")
        p.goto(self.ui.base + "/#/installningar")
        theme = p.locator("select:has(option[value=dark])")
        theme.select_option("dark")
        p.reload()
        test_ui.expect(theme).to_have_value("dark")
        # Kopielistan uppdateras lokalt så att övriga formulär får behålla pågående ändringar.
        pending = p.get_by_label("Nytt lösenord", exact=False)
        pending.fill("Tillfälligt prov")
        with p.expect_response(lambda r: r.url.endswith("/api/backups") and r.request.method == "POST") as saved:
            p.get_by_role("button", name="Skapa säkerhetskopia nu").click()
        self.assertEqual(saved.value.status, 200)
        test_ui.expect(pending).to_have_value("Tillfälligt prov")
        test_ui.expect(p.get_by_role("button", name="Ladda ned").first).to_be_visible()
        self.assertEqual(self.ui.errors, [])

    def test_identical_loan_names_on_mobile(self):
        import io
        import openpyxl

        p = self.p
        p.set_viewport_size({"width": 320, "height": 844})
        wb = openpyxl.Workbook()
        wb.active.title = "1"
        for row, balance in enumerate((100000, 50000), 2):
            wb.active[f"N{row}"] = "Banklån"
            wb.active[f"O{row}"] = balance
        buf = io.BytesIO()
        wb.save(buf)
        p.goto(self.ui.base + "/#/import")
        p.get_by_label("Välj Excel-fil").set_input_files(
            {
                "name": "lan.xlsx",
                "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "buffer": buf.getvalue(),
            }
        )
        p.get_by_label("År för månadsbladen 1–12").fill("2033")
        p.get_by_role("button", name="Förhandsgranska").click()
        choices = (
            p.locator("details")
            .filter(has_text="Välj lån för skuldraderna")
            .locator("select")
        )
        test_ui.expect(choices).to_have_count(2)
        test_ui.expect(choices.first).to_be_visible()
        test_ui.shot(p, "lan-320.png")
        self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), 320)
        for i in range(2):
            test_ui.expect(choices.nth(i)).to_have_value("stop")
            choices.nth(i).select_option(value=f"new:Banklån ({i + 1})")
        with p.expect_response("**/api/import/commit") as res:
            p.get_by_role("button", name="Importera", exact=True).click()
        self.assertEqual(res.value.status, 200)
        debts = p.evaluate(
            'async () => (await api("GET","/api/year/2033")).balances.debts'
        )
        self.assertEqual(
            sorted(d["balance"] for d in debts if d["name"].startswith("Banklån (")),
            [kr(50000), kr(100000)],
        )

    def test_reconciled_shortage(self):
        p = self.p
        tax = p.evaluate('() => ST.data.accounts.find(a => a.purpose === "tax").id')
        for label in ("Skatt", "Linser"):
            p.evaluate(
                'data => api("POST","/api/items",data)',
                dict(
                    year=2031,
                    month=3,
                    label=label,
                    budget=kr(750),
                    kind="reserve_payment",
                    account_id=tax,
                ),
            )
        p.evaluate(
            'id => api("POST","/api/accounts/"+id+"/check",{year:2031,month:3,balance:-150000})',
            tax,
        )
        p.goto(self.ui.base + "/#/manad/2031/3")
        test_ui.expect(
            p.get_by_role("button", name="Kontrollera avstämning")
        ).to_be_visible()
        test_ui.expect(
            p.get_by_role("button", name="Täck från disponibelt")
        ).to_have_count(0)
        self.assertEqual(p.evaluate("() => ST.data.summary.allocs.tax"), 0)
