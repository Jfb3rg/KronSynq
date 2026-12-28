"""Regressioner i granskningen av 1.0.6. Enbart fiktiva testdata."""
import datetime as dt
import unittest
from unittest.mock import patch

from app import calc, db, forward, history, planning, schedule_review, subs
from tests import test_ui
from tests.helpers import ServerMixin, TempDataMixin, kr
from tests.test_calc import add


class Planning(TempDataMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.start, self.dst = (2032, 1), (2032, 2)
        add(self.conn, *self.start, "bill", "Avgift", kr(90), series_key="avg")
        add(self.conn, *self.start, "bill", "El", kr(100))
        add(self.conn, *self.start, "net_salary", "Lön", kr(9000))
        self.mid, _ = db.get_or_create_month(self.conn, *self.dst)

    def test_preexisting_reused_schedule_number(self):
        add(self.conn, *self.start, "card_sub", "Äldre", kr(82), series_key="sub-1")
        self.conn.execute("INSERT INTO subscriptions(name,cycle,start_date) VALUES('Ny','month','2032-02-02')")
        self.conn.execute("INSERT INTO sub_prices(sub_id,amount,valid_from,currency) VALUES(1,9300,'2032-02-02','SEK')")
        calc.sync_subscriptions(self.conn, *self.dst)
        plan = planning.preview(self.conn, self.start, self.dst)
        self.assertIn("Äldre", [i["label"] for i in plan["rows"]])
        planning.apply(self.conn, plan)
        self.assertFalse(planning.preview(self.conn, self.start, self.dst)["rows"])

    def test_partial_one_off_different_series(self):
        add(self.conn, *self.dst, "bill", "El", kr(500), recurring=0)
        add(self.conn, *self.dst, "net_salary", "Extralön", kr(20), recurring=0)
        before = self.conn.total_changes
        _, feb, mar = planning.forecast(self.conn, 2032)[:3]
        self.assertEqual((feb["income"], feb["bills"]), (kr(20), kr(500)))
        self.assertEqual((mar["income"], mar["bills"]), (kr(9000), kr(190)))
        self.assertEqual(self.conn.total_changes, before)
        history.put(self.conn, f"month-status-{self.mid}", "done")
        self.assertEqual(planning.forecast(self.conn, 2032)[2]["income"], 0)

    def test_copy_cannot_change_checked_target(self):
        plan = planning.preview(self.conn, self.start, self.dst)
        self.conn.execute("INSERT INTO reserve_checks VALUES(1,2032,2,0)")
        with self.assertRaisesRegex(ValueError, "Avstämd"):
            planning.apply(self.conn, plan)
        self.assertFalse(calc.load_month(self.conn, *self.dst)[1])

    def test_forward_and_copy_have_matching_protection(self):
        add(self.conn, *self.dst, "bill", "Avgift", kr(90), series_key="avg")
        self.conn.execute("INSERT INTO debts(name) VALUES('Lån')")
        self.conn.execute("INSERT INTO debt_balances(debt_id,year,month,balance) VALUES(1,2032,2,1000)")
        db.get_or_create_month(self.conn, 2032, 3)
        account = self.conn.execute("INSERT INTO accounts(name,kind,purpose) VALUES('Fond','savings','isk')").lastrowid
        self.conn.execute("INSERT INTO investment_values VALUES(?,'2032-03-15',1000)", (account,))
        add(self.conn, 2032, 3, "bill", "Avgift", kr(90), series_key="avg")
        row = dict(calc.load_month(self.conn, *self.start)[1][0], year=2032, month=1)
        plan, ids = forward.preview(self.conn, row, kr(90), kr(100), None)
        self.assertFalse(ids)
        field = forward.month_preview(self.conn, self.start, "gross", 0, kr(9))
        reasons = [i["reason"] for i in plan["months"]]
        self.assertEqual(reasons, ["Avläst lånesaldo", "Avläst fondvärde"])
        self.assertEqual(reasons, [i["reason"] for i in field["months"][1:]])
        for m, reason in enumerate(reasons, 2):
            self.assertIn(reason, planning.preview(self.conn, self.start, (2032, m))["blocked"])

    def test_transfer_between_edits_survives_both_undos(self):
        other = self.conn.execute("INSERT INTO accounts(name,kind) VALUES('Reservkonto','savings')").lastrowid
        def edit(amt):
            before = history.snapshot(self.conn, self.start)
            self.conn.execute("UPDATE items SET budget=? WHERE series_key='avg'", (kr(amt),))
            history.record(self.conn, [before], "edit")
        edit(91)
        self.conn.execute("INSERT INTO account_transfers VALUES('flytt',2032,1,1,?,1000)", (other,))
        edit(92)
        for expected in [91, 90]:
            token = history.summary(self.conn, self.start)["token"]
            history.undo(self.conn, self.start, history.checked(self.conn, self.start, token))
            self.assertEqual(calc.load_month(self.conn, *self.start)[1][0]["budget"], kr(expected))
            self.assertEqual(self.conn.execute("SELECT amount FROM account_transfers").fetchone()[0], 1000)


class Api(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.url = "month/2032/1"

    def request(self, verb, url, expected=200, **body):
        code, result, _ = self.c.req(verb, "/api/" + url, body or None)
        self.assertEqual(code, expected, result if code != expected else "")
        return result

    def contract(self, day=1, name="Testfilm", **params):
        return self.request("POST", "subscriptions", name=name, cycle="month", start_date=f"2032-01-{day:02d}",
                            **dict({"amount": kr(70)}, **params))

    def test_copy_stale_after_completion(self):
        add(self.conn, 2031, 12, "bill", "Extra", kr(77))
        add(self.conn, 2032, 1, "bill", "Ordinarie", kr(2))
        data = dict(mode="full", year=2031, month=12)
        plan = self.request("POST", self.url + "/preview", **data)
        state = self.request("GET", self.url)
        self.request("POST", self.url + "/status", status="done", revision=state["status_revision"])
        self.request("POST", self.url + "/apply", 409, revision=plan["revision"], **data)
        locked = self.request("POST", self.url + "/preview", **data)
        self.assertIn("Klar", locked["blocked"])
        self.request("POST", self.url + "/apply", 400, revision=locked["revision"], **data)
        state = self.request("GET", self.url)
        self.assertEqual((state["month_states"][0], len(state["items"])), ("done", 1))

    def test_payroll_not_a_savings_target(self):
        body = dict(year=2032, month=1, kind="savings_transfer", label="Spar", budget=kr(99), paid=True)
        self.request("POST", "items", 400, account_id=1, **body)
        self.assertFalse(calc.load_month(self.conn, 2032, 1)[1])
        new = self.request("POST", "items", **body)
        self.request("PATCH", "items/"+str(new["item_id"]), 400, account_id=1)

    def test_existing_self_transfer_shows_warning_without_edit(self):
        iid = add(self.conn, 2032, 1, "savings_transfer", "Spar", kr(43), account_id=1)
        original = calc.load_month(self.conn, 2032, 1)
        state = self.request("GET", self.url)
        warning, = state["summary"]["warnings"]
        self.assertEqual((warning["type"], warning["item_id"]), ("same_account", iid))
        self.assertEqual(calc.load_month(self.conn, 2032, 1), original)
        updated = self.request("PATCH", f"items/{iid}", account_id=None)
        self.assertFalse(updated["summary"]["warnings"])

    def restart(self):
        self.contract(5)
        calc.sync_subscriptions(self.conn, 2032, 1)
        self.request("PATCH", "subscriptions/1", end_date="2032-01-11")

    def test_two_periods_sync_and_include(self):
        self.restart()
        result = self.contract(20, restart_of=1, include_period=dict(year=2032, month=1))
        self.assertEqual(result["included_count"], 1)
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, 1), 0)
        self.assertEqual(calc.month_summary(self.conn, 2032, 1)[2]["bills_total"], kr(140))
        self.assertFalse(schedule_review.preview(self.conn, 2032, 1)[0]["changes"])

    def test_two_periods_copy_review_and_sync(self):
        self.restart()
        self.contract(20, restart_of=1)
        add(self.conn, 2031, 12, "bill", "Hyra", kr(200))
        plan = planning.preview(self.conn, (2031, 12), (2032, 1))
        self.assertEqual([r["subscription_id"] for r in plan["rows"] if r.get("subscription_id")], [2])
        review = schedule_review.preview(self.conn, 2032, 1)[0]
        self.assertEqual(len(review["changes"]), 1)
        self.assertIsNone(review["changes"][0]["before"])
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, 1), 1)
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, 1), 0)

    def test_zero_needs_choice_and_preserves_note(self):
        row = add(self.conn, 2032, 1, "card_sub", "Testfilm", 0, note="Min notering")
        self.contract(10)
        result = self.request("POST", self.url + "/sync-subs")
        self.assertIn("inaktiv", result["result"]["warnings"][0])
        self.assertEqual(result["items"][0]["budget"], 0)
        path = "subscriptions/review/2032/1"
        plan = self.request("GET", path)
        self.assertTrue(plan["changes"][0]["inactive"])
        self.request("POST", path, revision=plan["revision"], selected=[0])
        item, = calc.load_month(self.conn, 2032, 1)[1]
        self.assertEqual((item["id"], item["budget"], item["note"]), (row, kr(70), "Min notering"))
        self.assertEqual(item["subscription_id"], 1)
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, 1), 0)

    def test_real_rate_for_new_price_keeps_old_payment(self):
        self.contract(10, amount=kr(10), currency="EUR")
        calc.sync_subscriptions(self.conn, 2032, 3)
        before = calc.load_month(self.conn, 2032, 3)[1][0]
        self.conn.execute("INSERT INTO fx_rates(currency,date,rate_micro) VALUES('EUR','2032-03-01',11000000)")
        self.assertEqual(subs.rate_for(self.conn, "EUR", dt.date(2032, 3, 10))[0], 11000000)
        self.request("POST", "subscriptions/1/prices", valid_from="2032-03-01", amount=kr(12), currency="EUR")
        change, = schedule_review.preview(self.conn, 2032, 3)[0]["changes"]
        self.assertEqual(change["after"]["budget"], kr(132))
        self.assertEqual((change["before"]["rate_source"], change["before"]["rate_date"]), ("reserv", "2032-03-10"))
        self.assertEqual((change["after"]["rate_source"], change["after"]["rate_date"]), ("manual", "2032-03-01"))
        self.assertEqual(change["after"]["rate_micro"], 11000000)
        self.assertEqual(before["budget"], kr(115))
        self.assertEqual(before, calc.load_month(self.conn, 2032, 3)[1][0])

    def test_reused_number_after_delete(self):
        self.contract()
        calc.sync_subscriptions(self.conn, 2032, 1)
        self.request("DELETE", "subscriptions/1")
        self.conn.execute("UPDATE items SET recurring=1")
        self.contract(name="Testspel")
        calc.sync_subscriptions(self.conn, 2032, 2)
        plan = planning.preview(self.conn, (2032, 1), (2032, 2))
        self.assertEqual([r["label"] for r in plan["rows"]], ["Testfilm"])
        self.assertEqual(self.conn.execute("SELECT id FROM subscriptions").fetchone()[0], 2)



@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class Browser(unittest.TestCase):
    def setUp(self):
        ui = self.ui = test_ui.UiTest()
        ui.setUp()
        self.addCleanup(ui.tearDown)
        ui.c.setup()
        self.auto = add(ui.conn, 2032, 1, "autogiro", "Testauto", kr(125), due_date="2032-01-12")
        add(ui.conn, 2032, 1, "bill", "Testhyra", kr(600))
        p = self.p = ui.page(1440, 900)
        p.set_default_timeout(5000)
        p.context.add_cookies([dict(name=k.name, value=k.value, url=ui.base) for k in ui.c.jar])
        self.today = self.enterContext(patch("app.calc.iso_today", return_value="2032-01-11"))
        p.goto(ui.base + "/#/manad/2032/1")
        self.badge = p.locator(f'tr[data-id="{self.auto}"] .c-paid')
        self.assertEqual(self.badge.text_content(), "Senare")

    def test_rollover_when_editing_another_row(self):
        self.today.return_value = "2032-01-12"
        with self.p.expect_response("**/api/items/*"):
            self.p.get_by_role("checkbox", name="Betald: Testhyra", exact=True).check()
        self.p.wait_for_function("ST.data.today==='2032-01-12'")
        self.assertEqual(self.badge.text_content(), "Medräknat")
        self.assertFalse(self.ui.errors)

    def test_focus_protects_unsaved_text(self):
        self.today.return_value = "2032-01-12"
        field = self.p.get_by_role("textbox", name="Budget Testhyra", exact=True)
        field.fill("710")
        self.p.evaluate("refreshPaymentDay()")
        self.assertEqual(field.input_value(), "710")
        self.assertEqual(self.badge.text_content(), "Senare")
        self.assertFalse(self.ui.errors)

    def test_refresh_and_mobile_targets(self):
        self.today.return_value = "2032-01-12"
        self.p.evaluate("refreshPaymentDay()")
        self.assertEqual(self.badge.text_content(), "Medräknat")
        for width in [320, 390, 768]:
            self.p.set_viewport_size(dict(width=width, height=800))
            sizes = self.p.locator(".fxbtn:visible").evaluate_all(
                "els=>els.map(e=>Math.min(e.offsetWidth,e.offsetHeight))")
            self.assertTrue(sizes and min(sizes) >= 40, sizes)
            self.assertFalse(self.p.evaluate("document.documentElement.scrollWidth>innerWidth"))
        self.p.evaluate("""undoDialog({undone:true,summary:{undo:{kept:[],cleared:[],status:[],
                          debts:[{name:'Testlån',reason:'Egna uppgifter'}]}}})""")
        self.assertIn("Testlån", self.p.locator("dialog[open]").inner_text())
        self.assertFalse(self.ui.errors)
