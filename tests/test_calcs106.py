"""Beständiga kalkylnummer och tydlig nollgräns för underhåll i 1.0.6. Alla namn och belopp är påhittade."""
import json
import unittest

from app import backup, calc, db, history
from tests import test_ui
from tests.helpers import ServerMixin, TempDataMixin, kr
from tests.test_calc import add


class SupportFloor(unittest.TestCase):
    def preview(self, *persons, **params):
        return calc.calc_preview("underhall", {"persons": list(persons), **params})

    LOW = {"name": "Barn A", "monthly": "100", "days": 4, "deduction_per_day": "40"}
    HIGH = {"name": "Barn B", "monthly": "300", "days": 1, "deduction_per_day": "40", "other_deduction": "10"}
    FORMULA = "Barn A: 100,00 kr − (4 dagar × 40,00 kr + 0,00 kr) = −60,00 kr"

    def setUp(self):
        self.text = lambda line: line["text"].replace("\u00a0", " ")

    def test_limit_shows_result_and_rule(self):
        for params in ({}, {"floor_zero": True}):
            result = self.preview(self.LOW, **params)
            self.assertEqual(self.text(result["lines"][0]), self.FORMULA + ". Aldrig under 0 kr ger 0,00 kr")
            self.assertEqual((result["lines"][0]["amount"], result["total"]), (0, 0))

    def test_rule_turned_off(self):
        result = self.preview(self.LOW, floor_zero=False)
        self.assertEqual(self.text(result["lines"][0]), self.FORMULA)
        self.assertEqual((result["lines"][0]["amount"], result["total"]), (-kr(60), -kr(60)))

    def test_two_persons_are_limited_separately(self):
        result = self.preview(self.LOW, self.HIGH)
        self.assertEqual([r["amount"] for r in result["lines"]], [0, kr(250)])
        self.assertEqual(result["total"], kr(250))
        self.assertIn("Aldrig under 0 kr", result["lines"][0]["text"])
        self.assertNotIn("Aldrig under 0 kr", result["lines"][1]["text"])
        self.assertEqual(self.preview(self.LOW, self.HIGH, floor_zero=False)["total"], kr(190))

    def test_exact_zero_needs_no_rule(self):
        result = self.preview(dict(self.LOW, monthly="160"))
        self.assertEqual(result["total"], 0)
        self.assertNotIn("Aldrig under 0 kr", result["lines"][0]["text"])


class CalcIdentity(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def api(self, method, path, expected=200, **body):
        code, result, _ = self.c.req(method, "/api/" + path, body or None)
        self.assertEqual(code, expected, result)
        return result

    def create(self, name, amount="100"):
        rows = self.api("POST", "calcs", type="fri", name=name,
                        params={"rows": [{"label": "Prov", "amount": amount}]})["calcs"]
        return next(r["id"] for r in rows if r["name"] == name)

    def book(self, cid, expected=200, month=1, **body):
        return self.api("POST", f"calcs/{cid}/book", expected, year=2031, month=month, **body)

    def delete(self, cid):
        self.api("DELETE", f"calcs/{cid}")

    def test_new_calculation_does_not_inherit_rows(self):
        a = self.create("Kalkyl A")
        self.book(a)
        self.delete(a)
        b = self.create("Kalkyl B", "250")
        self.assertNotEqual(a, b)
        self.assertEqual(self.book(b)["summary"]["bills_total"], kr(350))
        # En verklig dubbelbokning av B varnar och nämner bara B.
        rows = self.book(b, 409)["existing_rows"]
        self.assertEqual([(r["label"], r["budget"]) for r in rows], [("Kalkyl B", kr(250))])
        self.assertEqual(self.book(b, confirmed_rows=rows)["summary"]["bills_total"], kr(600))

    def test_number_is_never_reused_without_booking(self):
        a = self.create("Kalkyl A")
        self.delete(a)
        b = self.create("Kalkyl B")
        self.delete(b)
        self.assertEqual(self.create("Kalkyl C"), a + 2)
        self.book(a, 404)

    def test_changed_calculation_keeps_its_rows(self):
        a = self.create("Kalkyl A")
        self.book(a)
        self.api("PATCH", f"calcs/{a}", type="fri", name="Nytt namn", params={"rows": [{"amount": "120"}]})
        self.assertEqual(self.book(a, 409)["existing_rows"][0]["label"], "Kalkyl A")

    def test_copied_row_still_warns(self):
        a = self.create("Kalkyl A")
        self.book(a)
        args = dict(year=2031, month=1, mode="full")
        plan = self.api("POST", "month/2031/2/preview", **args)
        self.api("POST", "month/2031/2/apply", revision=plan["revision"], **args)
        self.assertEqual(len(self.book(a, 409, month=2)["existing_rows"]), 1)

    def test_undone_deletion_does_not_reach_new_calculation(self):
        a = self.create("Kalkyl A")
        row = self.book(a)["items"][0]
        self.api("DELETE", f"items/{row['id']}")
        self.delete(a)
        # Som i en databas från 1.0.5, där bara ångersteget minns numret.
        self.conn.execute("DELETE FROM meta WHERE key='calc-last-id'")
        db.init_db()
        b = self.create("Kalkyl B")
        self.assertNotEqual(a, b)
        undo = history.summary(self.conn, (2031, 1))
        self.api("POST", "month/2031/1/undo-change", token=undo["token"])
        self.assertEqual(self.conn.execute("SELECT series_key FROM items").fetchone()[0], f"calc-{a}")
        self.book(b)

    def test_failed_save_leaves_number_unused(self):
        self.api("POST", "calcs", 400, type="fri", name="Fel", params={"rows": [{"amount": "abc"}]})
        self.assertEqual(self.conn.execute("SELECT value FROM meta WHERE key='calc-last-id'").fetchone()[0], "0")


class OlderDatabase(TempDataMixin, unittest.TestCase):
    """Databaser från 1.0.5 saknar uppgiften om högsta nummer."""

    def last(self, conn=None):
        return int((conn or self.conn).execute("SELECT value FROM meta WHERE key='calc-last-id'").fetchone()[0])

    def forget(self):
        self.conn.execute("DELETE FROM meta WHERE key='calc-last-id'")

    def test_existing_rows_are_kept_and_reserve_their_numbers(self):
        self.conn.execute("INSERT INTO calcs(id,type,name) VALUES(3,'fri','Kvar')")
        add(self.conn, 2031, 1, "bill", "Äldre rad", kr(75), series_key="calc-8")
        add(self.conn, 2031, 1, "bill", "Annan serie", kr(75), series_key="calc-okänd")
        self.forget()
        before = [db.rows(self.conn.execute(f"SELECT * FROM {t}")) for t in ("calcs", "items", "months")]
        db.init_db()
        self.assertEqual([db.rows(self.conn.execute(f"SELECT * FROM {t}")) for t in ("calcs", "items", "months")], before)
        self.assertEqual(self.last(), 8)
        self.assertEqual(self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0], "4")
        with db.tx(self.conn):
            self.assertEqual(db.new_calc_id(self.conn), 9)
        db.init_db()
        self.assertEqual(self.last(), 9)

    def test_undo_and_import_data_reserve_numbers(self):
        row = {"rows": [{"label": "Text calc-99", "series_key": "calc-12"}]}
        nested = json.dumps([{"states": [{"copy": json.dumps(row)}]}])
        for value, expected in ((json.dumps(row), 12), (nested, 12)):
            self.forget()
            history.put(self.conn, "history-2031-1", value)
            db.init_db()
            self.assertEqual(self.last(), expected)
        self.conn.execute("INSERT INTO import_batches(file_sha256,snapshot) VALUES('prov',?)",
                          (json.dumps({"deleted_items": [{"series_key": "calc-15"}]}),))
        db.init_db()
        self.assertEqual(self.last(), 15)

    def test_restored_older_copy_reserves_numbers(self):
        self.conn.execute("INSERT INTO users(username,pw_hash) VALUES('testare','prov')")
        add(self.conn, 2031, 1, "bill", "Äldre rad", kr(75), series_key="calc-6")
        self.forget()
        path = backup.backup_path(backup.create_backup("prov"))
        self.conn.execute("DELETE FROM items")
        backup.restore_from_path(path)
        self.assertEqual(self.last(), 6)


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class Browser(unittest.TestCase):
    def test_limit_and_origin_are_visible_on_mobile(self):
        ui = test_ui.UiTest()
        ui.setUp()
        self.addCleanup(ui.tearDown)
        p = ui.page(320, 740)
        p.set_default_timeout(6000)
        ui.setup_and_import(p)
        p.evaluate("""async () => {
          const make = (name) => ({type:"underhall",name,params:{floor_zero:true,persons:[
            {name:"Barn A",monthly:"100",days:4,deduction_per_day:"40"}]}});
          let d = await api("POST","/api/calcs",make("Kalkyl A"));
          await api("POST",`/api/calcs/${d.calcs[0].id}/book`,{year:2025,month:1},matchRecord(d.calcs[0]));
          await api("PATCH",`/api/calcs/${d.calcs[0].id}`,make("Kalkyl B"),matchRecord(d.calcs[0]));
        }""")
        p.goto(ui.base + "/#/manad/2025/1")
        test_ui.expect(p.locator("h1.label")).to_have_text("Januari 2025")
        p.goto(ui.base + "/#/kalkyler")
        text = "= −60,00\u00a0kr. Aldrig under 0 kr ger 0,00\u00a0kr"
        test_ui.expect(p.locator(".cards2")).to_contain_text(text)
        p.get_by_role("button", name="Öppna").click()
        test_ui.expect(p.locator("dialog .calc-result")).to_contain_text(text)
        p.get_by_role("button", name="Avbryt").click()
        p.get_by_role("button", name="Bokför…").click()
        dialog = p.get_by_role("dialog", name="Bokför kalkyl")
        test_ui.expect(dialog).to_contain_text(text)
        dialog.get_by_role("button", name="Bokför", exact=True).click()
        confirm = p.get_by_role("dialog", name="Kalkylen finns redan")
        test_ui.expect(confirm).to_contain_text("Bokfört från ”Kalkyl A”, ett tidigare namn eller en borttagen kalkyl.")
        self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.assertEqual(ui.errors, [])


if __name__ == "__main__":
    unittest.main()
