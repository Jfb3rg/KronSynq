"""Årskopiering med månadsval per rad och samlat val för hela budgeten. Fiktiva data."""
import re
import unittest

from app import calc, db, planning
from tests.helpers import ServerMixin, kr
from tests.test_calc import add

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

SRC, YEAR = (2031, 12), 2032


class YearMixin(ServerMixin):
    def setUp(self):
        super().setUp()
        self.c.setup()
        add(self.conn, *SRC, "net_salary", "Provlön", kr(30000))
        self.fee = add(self.conn, *SRC, "bill", "Årsavgift", kr(480), due_date="2031-12-31")
        self.rent = add(self.conn, *SRC, "bill", "Provhyra", kr(8000))
        add(self.conn, *SRC, "bill", "Provköp", kr(99), recurring=0)

    def post(self, action, period=SRC, status=200, **kw):
        code, result, _ = self.c.req("POST", f"/api/month/{period[0]}/{period[1]}/{action}", kw)
        self.assertEqual(code, status, result)
        return result

    def choice(self, plan, iid):
        return next(c for c in plan["choices"] if c["id"] == iid)

    def months_with(self, label):
        return [m for m in range(1, 13) if any(i["label"] == label for i in calc.load_month(self.conn, YEAR, m)[1])]

    def add_loan(self, opening):
        debt = self.conn.execute("INSERT INTO debts(name,opening) VALUES('Provlån',?)", (opening,)).lastrowid
        return add(self.conn, *SRC, "debt_payment", "Provlån", kr(1010), debt_id=debt, amort=kr(1000), interest=kr(10))


class YearChoices(YearMixin, unittest.TestCase):
    def test_annual_total_counts_only_new_unlocked_months(self):
        fee = self.choice(self.post("copy-year/preview"), self.fee)
        self.assertEqual((fee["count"], fee["total"], fee["even"]), (12, kr(5760), True))
        add(self.conn, YEAR, 1, "bill", "Egen rad", kr(1))
        self.conn.execute("INSERT INTO reserve_checks VALUES(?,?,5,0)", (db.reserve_id(self.conn, "tax"), YEAR))
        plan = self.post("copy-year/preview")
        fee = self.choice(plan, self.fee)
        self.assertEqual([m["month"] for m in fee["months"]], [2, 3, 4, *range(6, 13)])
        self.assertEqual((plan["count"], fee["count"], fee["total"]), (10, 10, kr(4800)))
        self.post("copy-year/apply", revision=plan["revision"])
        self.assertEqual(self.months_with("Årsavgift"), [2, 3, 4, *range(6, 13)])
        self.assertIsNone(calc.load_month(self.conn, YEAR, 5)[0])

    def test_single_month_matches_saved_rows_and_undo(self):
        source = calc.load_month(self.conn, *SRC)
        pick = dict(excluded_months={str(self.fee): [m for m in range(1, 13) if m != 2]})
        plan = self.post("copy-year/preview", **pick)
        fee = self.choice(plan, self.fee)
        self.assertEqual((fee["count"], fee["total"]), (1, kr(480)))
        self.assertEqual([m["month"] for m in fee["months"] if m["state"] == "copy"], [2])
        self.assertEqual(self.choice(plan, self.rent)["count"], 12)
        self.assertEqual([m["bills"] for m in plan["months"]], [kr(8480 if m == 2 else 8000) for m in range(1, 13)])
        self.assertIsNone(calc.load_month(self.conn, YEAR, 1)[0])
        # Granskningen gäller exakt det urval som visades.
        self.post("copy-year/apply", status=409, revision=plan["revision"])
        self.post("copy-year/apply", status=409, revision=plan["revision"], excluded_months={str(self.fee): [2]})
        self.assertIsNone(calc.load_month(self.conn, YEAR, 1)[0])
        self.post("copy-year/apply", revision=plan["revision"], **pick)
        self.assertEqual(self.months_with("Årsavgift"), [2])
        self.assertEqual(self.months_with("Provhyra"), list(range(1, 13)))
        row = next(i for i in calc.load_month(self.conn, YEAR, 2)[1] if i["label"] == "Årsavgift")
        self.assertEqual((row["due_date"], row["paid"], row["actual"]), ("2032-02-29", 0, None))
        self.assertEqual(calc.load_month(self.conn, *SRC), source)
        undo = self.post("copy-year/undo-preview", (YEAR, 1))
        self.assertEqual(undo["months"], list(range(1, 13)))
        self.post("copy-year/undo", (YEAR, 1), revision=undo["revision"])
        self.assertFalse(self.conn.execute("SELECT 1 FROM months WHERE year=?", (YEAR,)).fetchone())

    def test_whole_row_excluded_and_old_call(self):
        plan = self.post("copy-year/preview", excluded=[self.fee])
        fee = self.choice(plan, self.fee)
        self.assertEqual((fee["count"], fee["total"], {m["state"] for m in fee["months"]}), (0, 0, {"off"}))
        self.post("copy-year/apply", revision=plan["revision"], excluded=[self.fee])
        self.assertEqual(self.months_with("Årsavgift"), [])

    def test_loan_total_follows_balance_and_skipped_month(self):
        loan = self.add_loan(kr(3500))  # 2 500 kr återstår efter december.
        states = lambda c: [m["state"] for m in c["months"]]
        pay = self.choice(self.post("copy-year/preview"), loan)
        self.assertEqual((pay["count"], pay["total"], pay["even"]), (3, kr(2530), False))
        self.assertEqual(states(pay), ["copy"] * 3 + ["ended"] * 9)
        pick = dict(excluded_months={str(loan): [2]})
        plan = self.post("copy-year/preview", **pick)
        pay = self.choice(plan, loan)
        self.assertEqual((pay["count"], pay["total"]), (3, kr(2530)))
        self.assertEqual(states(pay), ["copy", "off", "copy", "copy"] + ["ended"] * 8)
        self.post("copy-year/apply", revision=plan["revision"], **pick)
        saved = self.conn.execute("SELECT SUM(budget) FROM items JOIN months m ON m.id=month_id "
                                  "WHERE label='Provlån' AND m.year=?", (YEAR,)).fetchone()[0]
        self.assertEqual(saved, pay["total"])

    def test_payment_schedule_is_unaffected(self):
        self.c.req("POST", "/api/subscriptions", dict(name="Provskydd", amount=kr(315), cycle="year",
                                                      start_date="2031-03-31"))
        manual = add(self.conn, *SRC, "bill", "Provskydd", kr(315))
        plan = self.post("copy-year/preview", excluded_months={str(self.fee): [3]})
        self.assertNotIn(manual, [c["id"] for c in plan["choices"]])
        self.post("copy-year/apply", revision=plan["revision"], excluded_months={str(self.fee): [3]})
        self.assertEqual(self.months_with("Provskydd"), [3])

    def test_invalid_months(self):
        for bad in ([], "x", {"x": [1]}, {"-1": [1]}, {str(self.fee): 1}, {str(self.fee): [0]},
                    {str(self.fee): [13]}, {str(self.fee): [True]}, {str(self.fee): ["1"]}, {"9" * 5000: [1]}):
            self.post("copy-year/preview", status=400, excluded_months=bad)

    def test_recurring_mode_still_equals_full_without_once(self):
        def plan(mode, once=False):
            return planning.preview(self.conn, SRC, (YEAR, 1), mode, once=once)
        self.assertEqual(plan("full"), plan("recurring"))
        self.assertEqual({r["label"] for r in plan("full", True)["rows"]} - {r["label"] for r in plan("full")["rows"]},
                         {"Provköp"})
        body = dict(year=SRC[0], month=SRC[1], mode="recurring")
        proposal = self.post("preview", (YEAR, 1), **body)
        self.post("apply", (YEAR, 1), revision=proposal["revision"], **body)
        self.assertEqual(len(calc.load_month(self.conn, YEAR, 1)[1]), 3)


@unittest.skipIf(sync_playwright is None, "Playwright saknas")
class YearChoicesUi(YearMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.pw = sync_playwright().start()
        self.addCleanup(self.pw.stop)
        browser = self.pw.chromium.launch()
        self.addCleanup(browser.close)
        self.errors = []
        ctx = browser.new_context(viewport=dict(width=1440, height=900), locale="sv-SE")
        ctx.add_cookies([{"name": k.name, "value": k.value, "url": self.base} for k in self.c.jar])
        self.p = ctx.new_page()
        self.p.set_default_timeout(6000)
        self.p.on("pageerror", lambda e: self.errors.append(str(e)))
        self.p.on("console", lambda m: m.type == "error" and self.errors.append(m.text))

    def open_copy(self):
        self.p.goto(f"{self.base}/#/manad/{SRC[0]}/{SRC[1]}")
        self.p.get_by_role("button", name=re.compile("^Kopiera (till januari|hela månaden)")).first.click()
        return self.p.locator("dialog")

    def test_combined_choice(self):
        dlg = self.open_copy()
        self.assertEqual(dlg.get_by_label("Starta med").locator("option").all_text_contents(),
                         ["Kopiera månadsbudget", "Välj poster", "Tom månad"])
        expect(dlg).to_contain_text("3 nya poster")
        dlg.get_by_label("Ta med engångsposter").check()
        expect(dlg).to_contain_text("4 nya poster")
        self.assertEqual(self.errors, [])

    def test_open_totals_and_single_month(self):
        from tests.test_ui import shot
        self.add_loan(kr(3500))
        dlg = self.open_copy()
        dlg.get_by_label("Hela nästa år (2032)").check()
        rows = dlg.locator(".year-choices")
        fee = rows.get_by_role("checkbox", name=re.compile("^Årsavgift"))
        expect(fee).to_be_visible()
        expect(rows).to_contain_text("Årsavgift · 480,00\u00a0kr × 12 = 5\u00a0760,00\u00a0kr")
        expect(rows).to_contain_text("Provlån · 3 betalningar, totalt 2\u00a0530,00\u00a0kr")
        pick = rows.locator("details").filter(has=self.p.get_by_role("checkbox", name="Mars, Årsavgift", include_hidden=True))
        pick.locator("summary").click()
        pick.get_by_role("button", name="Avmarkera alla").click()
        expect(rows).to_contain_text("Årsavgift · Kopieras inte")
        march = pick.get_by_role("checkbox", name="Mars, Årsavgift")
        march.focus()
        self.p.keyboard.press("Space")
        expect(rows).to_contain_text("Årsavgift · 480,00\u00a0kr × 1 = 480,00\u00a0kr")
        expect(march).to_be_focused()
        expect(march).to_be_checked()
        for width in (320, 390, 768, 1440):
            self.p.set_viewport_size(dict(width=width, height=890))
            for theme in ("light", "dark"):
                self.p.emulate_media(color_scheme=theme)
                self.assertTrue(dlg.locator(".d-body").evaluate("e=>e.scrollWidth<=e.clientWidth"), width)
                shot(self.p, f"arsval-{width}-{theme}.png")
        rows.get_by_role("checkbox", name=re.compile("^Provhyra")).uncheck()
        expect(rows).to_contain_text("Provhyra · Kopieras inte")
        # Underlaget ändras i en annan flik. Urvalet ligger kvar men kräver ny granskning.
        self.conn.execute("UPDATE items SET budget=? WHERE id=?", (kr(500), self.fee))
        submit = dlg.get_by_role("button", name="Skapa 12 månader")
        submit.click()
        expect(dlg.get_by_role("alert")).to_contain_text("Granska förslaget igen")
        expect(rows).to_contain_text("Årsavgift · 500,00\u00a0kr × 1 = 500,00\u00a0kr")
        self.assertEqual(self.months_with("Årsavgift"), [])
        submit.click()
        expect(dlg).to_have_count(0)
        self.assertEqual(self.months_with("Årsavgift"), [3])
        self.assertEqual(self.months_with("Provhyra"), [])
        self.assertEqual([e for e in self.errors if "409" not in e], [])


if __name__ == "__main__":
    unittest.main()
