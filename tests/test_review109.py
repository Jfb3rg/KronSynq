"""Regressioner från slutgranskningen. Allt underlag skapas i testdatabasen."""
import unittest

from app import calc, db, planning
from tests import test_income109, test_ui
from tests.helpers import PASSWORD, ServerMixin, TempDataMixin, kr
from tests.test_calc import add, base_month
from tests.test_subscriptions105 import schedule


def reserve_example(conn):
    tax = db.reserve_id(conn, "tax")
    conn.execute("UPDATE accounts SET opening=0,opening_year=2031,opening_month=12 WHERE id=?", (tax,))
    deposit = add(conn, 2031, 12, "reserve_alloc", "Överföring", kr(500), account_id=tax)
    add(conn, 2031, 12, "reserve_payment", "Skatt", kr(500), account_id=tax, paid=1)
    return tax, deposit


class Review(TempDataMixin, unittest.TestCase):
    def test_return_after_once_or_lifetime(self):
        for name, cycle in (("Moln", "once"), ("Film", "lifetime")):
            schedule(self.conn, name, cycle, start="2030-07-14")
            add(self.conn, 2031, 12, "card_sub", name, kr(99), recurring=1, paid=1)
        src = (2031, 12)
        before = self.conn.total_changes
        forecast = planning.forecast(self.conn, 2032)
        self.assertEqual([m["bills"] for m in forecast], [kr(198)] * 12)
        year, plans = planning.preview_year(self.conn, src)
        self.assertEqual([(i["label"], i["count"]) for i in year["choices"]], [("Moln", 12), ("Film", 12)])
        self.assertEqual(sum(m["bills"] for m in year["months"]), kr(2376))
        january = planning.preview(self.conn, src, (2032, 1))
        self.assertEqual(self.conn.total_changes, before)
        planning.apply(self.conn, january)
        for plan in plans[1:]:
            planning.apply(self.conn, plan)
        for m in range(1, 13):
            rows = calc.load_month(self.conn, 2032, m)[1]
            self.assertEqual(sorted(i["label"] for i in rows), ["Film", "Moln"])
            self.assertTrue(all(not i["paid"] and not i["subscription_id"] for i in rows))
        self.assertTrue(all(i["paid"] for i in calc.load_month(self.conn, *src)[1]))

    def test_single_charge_in_between_does_not_end_the_series(self):
        src = (2031, 12)
        add(self.conn, *src, "card_sub", "Moln", kr(99))
        schedule(self.conn, "Moln", "once", start="2032-03-10", amount=kr(500))
        expected = [kr(99)] * 12
        expected[2] = kr(500)
        year, _ = planning.preview_year(self.conn, src)
        self.assertEqual([m["bills"] for m in year["months"]], expected)
        self.assertEqual([m["bills"] for m in planning.forecast(self.conn, 2032)], expected)
        self.assertEqual([r["budget"] for r in planning.preview(self.conn, src, (2032, 4))["rows"]], [kr(99)])

    def test_copy_through_a_single_charge(self):
        src, march, april = (2032, 2), (2032, 3), (2032, 4)
        iid = add(self.conn, *src, "card_sub", "Moln", kr(99), paid=1, due_date="2032-02-08")
        schedule(self.conn, "Moln", "once", start="2032-03-10", amount=kr(500))
        planning.apply(self.conn, planning.preview(self.conn, src, march))
        self.assertEqual([r["budget"] for r in calc.load_month(self.conn, *march)[1]], [kr(500)])
        self.assertEqual(planning.forecast(self.conn, 2032)[3]["bills"], kr(99))
        plan = planning.preview(self.conn, march, april)
        self.assertTrue(any("återupptas" in text for text in plan["notes"]))
        planning.apply(self.conn, plan)
        row, = calc.load_month(self.conn, *april)[1]
        self.assertEqual((row["budget"], row["due_date"], row["paid"]), (kr(99), "2032-04-08", 0))
        self.assertIsNone(row["subscription_id"])
        self.assertFalse(planning.preview(self.conn, march, april)["rows"])
        planning.undo(self.conn, april)
        self.conn.execute("UPDATE items SET recurring=0 WHERE id=?", (iid,))
        self.assertFalse(planning.preview(self.conn, march, april)["rows"])

    def test_only_the_purchase_was_selected(self):
        src = (2031, 12)
        iid = add(self.conn, *src, "card_sub", "Moln", kr(99))
        schedule(self.conn, "Moln", "once", start="2032-03-10", amount=kr(500))
        _, plans = planning.preview_year(self.conn, src, excluded=[iid])
        planning.apply(self.conn, plans[2])
        self.assertFalse(planning.preview(self.conn, (2032, 3), (2032, 4))["rows"])

    def test_two_purchases_and_a_changed_note(self):
        src, march = (2032, 2), (2032, 3)
        iid = add(self.conn, *src, "card_sub", "Moln", kr(99))
        db.get_or_create_month(self.conn, *march)
        for day in ("10", "20"):
            schedule(self.conn, "Moln", "once", start="2032-03-" + day, amount=kr(500))
        planning.apply(self.conn, planning.preview(self.conn, src, march))
        self.assertEqual(len(calc.load_month(self.conn, *march)[1]), 2)
        self.conn.execute("UPDATE items SET note='Ny anteckning', sort=7 WHERE id=?", (iid,))
        proposed, = planning.preview(self.conn, march, (2032, 4))["rows"]
        self.assertEqual((proposed["budget"], proposed["note"]), (kr(99), "Ny anteckning"))
        self.assertEqual(planning.forecast(self.conn, 2032)[3]["bills"], kr(99))

    def test_active_yearly_and_single_payment(self):
        for name, cycle in (("År", "year"), ("Engång", "once")):
            schedule(self.conn, name, cycle, start="2031-12-01", amount=kr(1200))
            add(self.conn, 2031, 12, "card_sub", name, kr(1200))
        expected = [0] * 11 + [kr(1200)]
        year, _ = planning.preview_year(self.conn, (2031, 12))
        self.assertEqual([m["bills"] for m in year["months"]], expected)
        self.assertEqual([m["bills"] for m in planning.forecast(self.conn, 2032)], expected)

    def test_booked_shortage(self):
        tax, deposit = reserve_example(self.conn)
        def summary():
            return calc.month_summary(self.conn, 2031, 12)[2]
        before = self.conn.total_changes
        warning, = summary()["warnings"]
        self.assertEqual(self.conn.total_changes, before)
        self.assertEqual(warning["type"], "reserve_booked_shortage")
        self.assertEqual((warning["balance"], warning["pending_ids"]), (-kr(500), [deposit]))
        self.assertEqual(summary()["disposable"], -kr(500))
        self.conn.execute("UPDATE items SET paid=1 WHERE id=?", (deposit,))
        self.assertFalse(summary()["warnings"])
        self.assertEqual(summary()["disposable"], -kr(500))
        self.assertEqual(calc.account_ledger(self.conn, tax)["actual_balance"], 0)

    def test_budget_only_reconciliation_and_planned_shortage(self):
        tax, deposit = reserve_example(self.conn)
        def warnings():
            return calc.month_summary(self.conn, 2031, 12)[2]["warnings"]
        self.conn.execute("UPDATE accounts SET budget_only=1 WHERE id=?", (tax,))
        self.assertFalse(warnings())
        self.conn.execute("UPDATE accounts SET budget_only=0 WHERE id=?", (tax,))
        self.conn.execute("UPDATE items SET budget=? WHERE id=?", (kr(400), deposit))
        w, = warnings()
        self.assertEqual((w["type"], w["shortage"]), ("reserve_shortage", kr(100)))
        self.conn.execute("INSERT INTO reserve_checks(account_id,year,month,balance) VALUES(?,2031,12,0)", (tax,))
        self.assertFalse(warnings())

    def test_deposits_with_actual_and_multiple_pending(self):
        tax, deposit = reserve_example(self.conn)
        other = add(self.conn, 2031, 12, "reserve_alloc", "Extra", kr(50), account_id=tax)
        add(self.conn, 2031, 12, "reserve_alloc", "Bekräftad", kr(80), account_id=tax, actual=kr(40))
        add(self.conn, 2031, 12, "reserve_alloc", "Ingen", 0, account_id=tax)
        w, = calc.month_summary(self.conn, 2031, 12)[2]["warnings"]
        self.assertEqual((w["balance"], w["pending"]), (-kr(460), kr(550)))
        self.assertEqual(w["pending_ids"], [deposit, other])


class CopyHistory(ServerMixin, unittest.TestCase):
    def test_reset_and_undo_after_reused_identifier(self):
        self.c.setup()
        src, march, april = (2032, 2), (2032, 3), (2032, 4)
        url = "/api/month/2032/3"
        add(self.conn, *src, "card_sub", "Moln", kr(99))
        schedule(self.conn, "Moln", "once", start="2032-03-10", amount=kr(500))
        planning.apply(self.conn, planning.preview(self.conn, src, march))
        old_id = calc.load_month(self.conn, *march)[1][0]["id"]
        for method, suffix in (("POST", "/reset"), ("DELETE", "")):
            revision = self.c.req("GET", url)[1]["clear"]["revision"]
            status, data, _ = self.c.req(method, url + suffix, dict(password=PASSWORD, revision=revision))
            self.assertEqual(status, 200, data)
            self.assertIsNone(planning.undo_preview(self.conn, march))
            if method == "POST":
                self.assertEqual(planning.preview(self.conn, march, april)["rows"][0]["budget"], kr(99))
            else:
                token = self.c.req("GET", url)[1]["last_change"]["token"]
                self.assertEqual(add(self.conn, 2033, 5, "bill", "Test", kr(9)), old_id)
                status, data, _ = self.c.req("POST", url + "/undo-change", dict(password=PASSWORD, token=token))
                self.assertEqual(status, 200, data)
                self.assertNotEqual(data["items"][0]["id"], old_id)
                self.assertEqual(planning.preview(self.conn, march, april)["rows"][0]["budget"], kr(99))


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class Browser(unittest.TestCase):
    def setUp(self):
        ui = self.ui = test_ui.UiTest()
        ui.setUp()
        self.addCleanup(ui.tearDown)
        ui.c.setup()
        p = self.p = ui.page(390, 844)
        p.set_default_timeout(4500)
        p.context.add_cookies([dict(name=k.name, value=k.value, url=ui.base) for k in ui.c.jar])

    def tearDown(self):
        self.assertEqual(self.ui.errors, [])

    def test_income_import_choice(self):
        source = test_income109.IncomeBase()
        source.setUp()
        try:
            source.incomes()
            data = source.export(edit=test_income109.set_type("Okänd", 4, 5))
        finally:
            source.tearDown()
        p = self.p
        p.goto(self.ui.base + "/#/import")
        p.get_by_label("Välj Excel-fil").set_input_files(
            {"name": "prov.xlsx", "buffer": data,
             "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"})
        p.get_by_label("År för månadsbladen 1–12").fill("2025")
        p.get_by_role("button", name="Förhandsgranska").click()
        questions = p.locator('#imp-questions [data-type="income_kind"]')
        test_ui.expect(questions.locator("summary")).to_have_text("Kontrollera inkomsttyp (2)")
        questions.locator("summary").click()
        picks = questions.locator("select")
        test_ui.expect(picks).to_have_count(2)
        picks.nth(0).select_option(label="Utbetald lön")
        picks.nth(1).select_option(label="Bidrag")
        with p.expect_response("**/api/import/commit") as response:
            p.get_by_role("button", name="Importera", exact=True).click()
        self.assertTrue(response.value.ok)
        rows = calc.load_month(self.ui.conn, 2025, 1)[1]
        self.assertEqual({i["label"]: i["kind"] for i in rows}, test_income109.MISLEADING)

    def test_confirm_existing_deposit(self):
        tax, _ = reserve_example(self.ui.conn)
        p = self.p
        p.goto(self.ui.base + "/#/manad/2031/12")
        alert = p.locator("#m-sum .warn")
        test_ui.expect(alert).to_contain_text("negativt bokfört saldo −500,00 kr")
        test_ui.expect(alert.get_by_text("Täck från disponibelt")).to_have_count(0)
        alert.get_by_role("button", name="Kontrollera avsättning").click()
        dialog = p.locator("dialog")
        dialog.get_by_label("Betald", exact=True).check()
        dialog.get_by_role("button", name="Spara", exact=True).click()
        test_ui.expect(alert).to_have_count(0)
        self.assertEqual(calc.account_ledger(self.ui.conn, tax)["actual_balance"], 0)
        self.assertEqual(len(calc.load_month(self.ui.conn, 2031, 12)[1]), 2)

    def test_weekly_amounts(self):
        base_month(self.ui.conn)
        p = self.p
        p.goto(self.ui.base + "/#/manad/2025/1")
        details = p.locator(".overview-grid")
        details.locator("summary").click()
        for width in (320, 390, 1000):
            p.set_viewport_size(dict(width=width, height=844))
            for title, amount in (("Kvar att leva för", "3 625,00 kr"), ("Levnadsbudget", "2 500,00 kr")):
                cell = details.locator(".sumgrid > div").filter(has_text=title + " per vecka")
                test_ui.expect(cell).to_be_visible()
                test_ui.expect(cell).to_contain_text(amount)
                cell.get_by_role("button").click()
                test_ui.expect(p.locator("dialog .ftext")).to_contain_text("/ 4 veckor = " + amount)
                p.locator("dialog").get_by_text("Stäng", exact=True).click()
            self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), width)
        p.set_viewport_size(dict(width=1001, height=844))
        test_ui.expect(details).to_have_count(0)
        test_ui.expect(p.locator(".hero")).to_contain_text("3 625,00 kr/vecka")
