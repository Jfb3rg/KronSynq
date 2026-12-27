"""Månad, prognos och jämförelser med fiktiva poster."""
import unittest
from unittest.mock import patch

from app import db, planning
from tests import test_ui
from tests.helpers import ServerMixin, kr
from tests.test_calc import add


class Month106(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()
        self.path = "/api/month/2032/12/"
        self.data = dict(field="gross", before=0, amount=kr(730))
        self.start = (2032, 12)
        self.next = (2033, 1)
        for p in (self.start, self.next):
            add(self.conn, *p, "bill", "Testhyra", kr(82), due_date="2032-12-10")

    def post(self, url, code=200, **body):
        status, result, _ = self.c.req("POST", self.path + url, body)
        self.assertEqual(status, code, result)
        return result

    def snapshot(self):
        return list(map(tuple, self.conn.execute("SELECT * FROM months ORDER BY year,month")))

    def test_preview_skip_and_undo(self):
        for m in (2, 3, 4):
            db.get_or_create_month(self.conn, 2033, m)
        self.conn.execute("UPDATE months SET gross=1 WHERE month=2")
        self.conn.execute("INSERT INTO meta SELECT 'month-status-'||id,'done' FROM months WHERE month=3")
        self.conn.execute("INSERT INTO reserve_checks VALUES(?,2033,4,0)", (db.reserve_id(self.conn, "tax"),))
        old = self.snapshot()
        plan = self.post("forward/preview", **self.data)
        self.assertEqual(self.snapshot(), old)
        self.assertEqual([r["reason"] for r in plan["months"]],
                         [None, None, "Eget belopp", "Klar månad", "Avstämd månad"])
        result = self.post("forward/apply", revision=plan["revision"], **self.data)
        self.assertEqual([r[0] for r in self.conn.execute("SELECT gross FROM months ORDER BY year,month")],
                         [kr(730), kr(730), 1, 0, 0])
        last = result["last_change"]
        self.assertEqual(last["periods"], [[2032, 12], [2033, 1]])
        self.post("undo-change", token=last["token"])
        self.assertEqual(old, self.snapshot())

    def test_stale_preview_and_undo(self):
        data = dict(self.data, field="living_budget")
        plan = self.post("forward/preview", **data)
        self.conn.execute("UPDATE months SET living_budget=1 WHERE month=1")
        self.post("forward/apply", 409, revision=plan["revision"], **data)
        self.assertEqual(self.conn.execute("SELECT SUM(living_budget) FROM months").fetchone()[0], 1)
        self.conn.execute("UPDATE months SET living_budget=0")
        plan = self.post("forward/preview", **data)
        result = self.post("forward/apply", revision=plan["revision"], **data)
        self.conn.execute("UPDATE months SET note='Nyare' WHERE month=1")
        old = self.snapshot()
        self.post("undo-change", 409, token=result["last_change"]["token"])
        self.assertEqual(self.snapshot(), old)

    def test_limits(self):
        for fields in (dict(field="note"), dict(amount=-1), dict(amount=0), dict(before=1)):
            self.post("forward/preview", 400, **{**self.data, **fields})
        self.conn.execute("INSERT INTO meta SELECT 'month-status-'||id,'done' FROM months WHERE month=12")
        self.post("forward/preview", 400, **self.data)

    def test_forecast_origin_and_zero(self):
        add(self.conn, *self.start, "net_salary", "Testinkomst", kr(501))
        self.conn.execute("UPDATE months SET living_budget=401 WHERE month=12")
        add(self.conn, *self.start, "bill", "Kort", kr(55), method="kreditkort")
        add(self.conn, *self.start, "reserve_alloc", "Reserv", kr(33), account_id=db.reserve_id(self.conn, "tax"))
        old = self.snapshot()
        partial, empty = planning.forecast(self.conn, 2033)[:2]
        self.assertEqual((partial["partial"], partial["living"], partial["next_living"]), (True, 0, 401))
        self.assertEqual((empty["planned"], empty["living"], empty["living_origin"]), (False, 401, self.start))
        self.assertEqual(self.snapshot(), old)
        self.conn.execute("INSERT INTO meta SELECT 'month-status-'||id,'done' FROM months WHERE month=1")
        january, february = planning.forecast(self.conn, 2033)[:2]
        self.assertEqual((january["partial"], february["living"], february["living_origin"]), (False, 0, self.next))
        for r in [partial, empty, january, february]:
            self.assertEqual(sum(i["cash"] for i in r["entries"]) - r["living"], r["cash"])
            self.assertEqual(sum(i["actual"] for i in r["entries"]), r["actual"])

    def test_compare_duplicate_and_zero(self):
        add(self.conn, *self.start, "bill", "Testhyra", kr(42))
        add(self.conn, *self.next, "bill", "Testhyra", kr(42), actual=0)
        add(self.conn, *self.next, "bill", "Nollrad", 0)
        status, data, _ = self.c.req("GET", "/api/compare/2032/12/2033/1")
        self.assertEqual(status, 200)
        self.assertEqual([r["difference"] for r in data["changes"]], [-kr(42), 0])
        self.assertEqual(len(data["changes"][0]["rows"][1]), 2)
        self.assertEqual(data["changes"][1]["amounts"], [None, 0])
        missing = planning.compare_months(self.conn, self.start, (2033, 2))
        self.assertIsNone(missing["columns"][1])
        self.assertEqual(missing["changes"], [])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM months").fetchone()[0], 2)

    @patch("app.calc.iso_today", return_value="2032-12-12")
    def test_payment_status(self, _):
        for name, fields in [("Idag", {}), ("Automatisk", dict(method="autogiro")),
                             ("Kort", dict(method="kreditkort")), ("Klar", dict(paid=1))]:
            add(self.conn, *self.start, "bill", name, kr(14),
                due_date="2032-12-12" if name == "Idag" else "2032-12-11", **fields)
        add(self.conn, *self.start, "autogiro", "Senare", kr(15), due_date="2032-12-13")
        add(self.conn, *self.next, "autogiro", "Tidigt", kr(3), due_date="2032-12-01")
        _, future, _ = self.c.req("GET", "/api/month/2033/1")
        self.assertEqual(future["items"][1]["debit_on"], "2033-01-01")
        _, data, _ = self.c.req("GET", self.path.rstrip("/"))
        self.assertEqual([r["label"] for r in data["items"] if r["overdue"]], ["Testhyra"])
        for state, key in [("unpaid", "remaining"), ("pending", "auto_pending"), ("paid", "paid_total")]:
            self.assertEqual(sum(i["eff"] for i in data["items"] if i["payment_state"] == state),
                             data["summary"][key])


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class MonthBrowser(unittest.TestCase):
    def setUp(self):
        ui = self.ui = test_ui.UiTest()
        ui.setUp()
        self.addCleanup(ui.tearDown)
        ui.c.setup()
        add(ui.conn, 2032, 12, "bill", "Testhyra", kr(82))
        add(ui.conn, 2032, 12, "net_salary", "Testlön", kr(990))
        add(ui.conn, 2033, 1, "bill", "Testhyra", kr(86))
        p = self.p = ui.page(320, 760)
        p.set_default_timeout(5000)
        p.context.add_cookies([dict(name=k.name, value=k.value, url=ui.base) for k in ui.c.jar])
        p.goto(ui.base + "/#/manad/2032/12")
        p.locator(".payment-tools").wait_for()

    def button(self, name):
        return self.p.get_by_role("button", name=name, exact=True)

    def test_mobile_review_and_undo(self):
        p = self.p
        expect = test_ui.expect
        self.button("Obetalda").click()
        expect(p.locator(".filter-total")).to_contain_text("82,00 kr")
        expect(p.locator(".group-add")).to_be_visible()
        self.button("Fäll ihop alla").click()
        expect(p.locator(".group-add")).to_be_hidden()
        self.button("Månadsval").click()
        expect(self.button("Rensa månad")).to_be_visible()
        self.button("Ändra belopp framåt").click()
        p.get_by_label("Nytt belopp").fill("111")
        self.button("Granska framåt").dblclick()
        expect(p.locator("dialog")).to_contain_text("Januari 2033")
        p.get_by_label("Nytt belopp").press("Enter")
        expect(self.button("Spara framåt")).to_be_visible()
        self.assertEqual(self.ui.conn.execute("SELECT SUM(living_budget) FROM months").fetchone()[0], 0)
        p.get_by_label("Nytt belopp").fill("112")
        expect(self.button("Spara framåt")).to_have_count(0)
        self.button("Granska framåt").click()
        self.button("Spara framåt").click()
        self.button("Ångra ändring framåt").click()
        expect(p.locator("dialog")).to_contain_text("januari 2033")
        self.button("Ångra ändring").click()
        expect(p.locator("dialog")).to_have_count(0)
        self.assertEqual(self.ui.conn.execute("SELECT SUM(living_budget) FROM months").fetchone()[0], 0)
        self.assertEqual(self.ui.errors, [])

    def test_compare_and_reveal(self):
        p = self.p
        expect = test_ui.expect
        p.goto(self.ui.base + "/#/ar/2033/2032")
        self.button("Visa prognos för februari 2033").click()
        expect(p.locator("dialog")).to_contain_text("Testlön")
        p.keyboard.press("Escape")
        self.button("Jämför månader").click()
        self.button("Jämför").click()
        expect(p.locator(".year-detail")).to_contain_text("Testhyra")
        for table in p.locator(".year-detail .tablewrap").all():
            self.assertTrue(table.evaluate("el=>el.scrollWidth<=el.clientWidth"))
        p.get_by_label("Till månad").select_option("2")
        self.button("Jämför").click()
        expect(p.locator(".year-detail")).to_contain_text("Februari 2033 saknar budget")
        p.get_by_label("Till månad").select_option("1")
        self.button("Jämför").click()
        p.locator("dialog section tr").filter(has_text="Testhyra").get_by_role("button").last.click()
        expect(p.locator("h1.label")).to_have_text("Januari 2033")
        expect(p.locator(".found-row")).to_be_visible()
        self.assertEqual(self.ui.errors, [])

    def test_overdue_focus_and_reserve(self):
        p = self.p
        expect = test_ui.expect
        c = self.ui.conn
        add(c, 2019, 3, "bill", "Testavgift", kr(90), due_date="2019-03-05", method="swish", actual=kr(77))
        add(c, 2019, 3, "reserve_alloc", "Provreserv", kr(36), account_id=db.reserve_id(c, "tax"))
        p.goto(self.ui.base + "/#/manad/2019/3")
        mobile = p.locator(".mlist li").filter(has_text="Testavgift")
        expect(mobile).to_contain_text("Förfallen 2019-03-05")
        expect(mobile).to_contain_text("Swish")
        expect(mobile).to_contain_text("utfall 77,00 kr")
        p.set_viewport_size(dict(width=1440, height=920))
        checkbox = p.get_by_role("checkbox", name="Betald: Testavgift", exact=True)
        checkbox.press("Space")
        expect(p.locator("#save-status")).to_have_text("Sparat")
        expect(checkbox).to_be_focused()
        expect(p.locator("table.items")).not_to_have_count(0)
        expect(p.locator("table.items .neg").filter(has_text="Förfallen")).to_have_count(0)
        amount = p.get_by_label("Utfall Provreserv", exact=True)
        amount.fill("34")
        amount.press("Enter")
        expect(p.locator("table.items tr[data-kind=reserve_alloc]")).to_contain_text("Intern avsättning · överförd")
        self.assertEqual(self.ui.errors, [])
