"""Samma abonnemang som avtal och som manuell eller importerad post. Enbart fiktiva uppgifter."""
import unittest

from app import calc, planning
from tests.helpers import TempDataMixin, kr
from tests.test_calc import add

JAN, FEB = (2031, 1), (2031, 2)
AVTAL, MANUELL = kr(129), kr(99)


class SubscriptionOverlapTest(TempDataMixin, unittest.TestCase):
    def avtal(self, name="Film Plus", start="2031-01-10"):
        sid = self.conn.execute("INSERT INTO subscriptions(name, cycle, start_date) VALUES(?,'month',?)",
                                (name, start)).lastrowid
        self.conn.execute("INSERT INTO sub_prices(sub_id, valid_from, amount) VALUES(?,?,?)", (sid, start, AVTAL))
        return sid

    def rows(self, ym):
        return calc.load_month(self.conn, *ym)[1]

    def lankad_i_februari(self):
        """Avtalet är redan bokfört och betalt i målmånaden, med ett utfall som skiljer sig från budgeten."""
        sid = self.avtal(start="2031-02-10")
        self.assertEqual(calc.sync_subscriptions(self.conn, *FEB), 1)
        self.conn.execute("UPDATE items SET actual=?, paid=1 WHERE subscription_id=?", (kr(135), sid))
        return self.rows(FEB)

    def kopiera(self, **kwargs):
        plan = planning.preview(self.conn, JAN, FEB, **kwargs)
        planning.apply(self.conn, plan)
        return plan

    # ---------- Befintligt skydd ----------

    def test_synk_behaller_manuell_eller_importerad_post(self):
        self.avtal()
        for month, (kind, label, extra) in enumerate((
            ("bill", "Film Plus", {}),
            ("autogiro", "  FILM plus ", {}),
            ("card_sub", "film plus", dict(source_ref="3!L2", import_batch=1)),
        ), 1):
            with self.subTest(kind=kind, label=label):
                add(self.conn, 2031, month, kind, label, MANUELL, actual=kr(101), paid=1, note="Egen", **extra)
                before = self.rows((2031, month))
                self.assertEqual(calc.sync_subscriptions(self.conn, 2031, month), 0)
                self.assertEqual(self.rows((2031, month)), before)

    def test_kopiering_ersatter_manuell_post_med_avtalet_en_gang(self):
        sid = self.avtal()
        add(self.conn, *JAN, "bill", " film PLUS ", MANUELL, actual=kr(101), paid=1)
        before = self.rows(JAN)
        self.assertEqual(self.kopiera()["conflicts"], [" film PLUS "])
        after = self.rows(FEB)
        self.assertEqual([(i["subscription_id"], i["budget"], i["actual"], i["paid"]) for i in after],
                         [(sid, AVTAL, None, 0)])
        self.assertEqual(self.rows(JAN), before)

    def test_kopiering_bevarar_manuell_post_i_malet(self):
        self.avtal()
        add(self.conn, *JAN, "net_salary", "Lön", kr(30000))
        add(self.conn, *FEB, "autogiro", "FILM PLUS", MANUELL, actual=kr(101), paid=1)
        before = self.rows(FEB)
        self.assertEqual(self.kopiera()["conflicts"], ["Film Plus"])
        after = self.rows(FEB)
        self.assertEqual([i for i in after if i["kind"] != "net_salary"], before)
        self.assertEqual(len(after), 2)

    def test_kopiering_bevarar_lankad_post_av_samma_typ(self):
        before = self.lankad_i_februari()
        add(self.conn, *JAN, "card_sub", " FILM plus", MANUELL)
        self.kopiera()
        self.assertEqual(self.rows(FEB), before)

    def test_prognos_raknar_avtalet_en_gang(self):
        self.avtal()
        add(self.conn, *JAN, "bill", " FILM plus ", MANUELL, actual=kr(101), paid=1)
        changes = self.conn.total_changes
        months = planning.forecast(self.conn, 2031)
        # Januari är planerad och räknas med eget utfall. Därefter gäller avtalets pris.
        self.assertEqual([m["bills"] for m in months], [kr(101)] + [AVTAL] * 11)
        self.assertEqual(months[0]["actual"], -kr(101))
        self.assertEqual(self.conn.total_changes, changes)

    # ---------- Skydd mot dubbelräkning ----------

    def test_lankad_post_i_malet_och_annan_typ_i_kallan(self):
        before = self.lankad_i_februari()
        ids = [add(self.conn, *JAN, kind, "Film Plus", MANUELL) for kind in ("bill", "autogiro")]
        for iid in ids:
            for mode in ("full", "recurring", "select"):
                with self.subTest(item=iid, mode=mode):
                    plan = planning.preview(self.conn, JAN, FEB, mode, selected=[iid])
                    self.assertEqual([(r["kind"], r["label"]) for r in plan["rows"]], [])
                    self.assertIn("Film Plus", plan["conflicts"])
        self.kopiera()
        self.assertEqual(self.rows(FEB), before)

    def test_upprepad_kopiering_ger_ingen_dubblett(self):
        """Första kopieringen skapar avtalets post. Den andra får inte lägga till den manuella."""
        self.avtal()
        add(self.conn, *JAN, "bill", "Film Plus", MANUELL)
        self.kopiera()
        after = self.rows(FEB)
        self.assertEqual(len(after), 1)
        self.kopiera()
        self.assertEqual([(i["kind"], i["budget"]) for i in self.rows(FEB)], [("card_sub", AVTAL)])

    def test_flera_mellanslag_inne_i_namnet(self):
        """Excel-importen slår redan ihop inre blanktecken i _norm. Avtalsskyddet bör göra likadant."""
        self.avtal()
        for month, label in enumerate(("Film  Plus", "Film\u00a0Plus"), 1):
            with self.subTest(label=label):
                add(self.conn, 2031, month, "bill", label, MANUELL)
                self.assertEqual(calc.sync_subscriptions(self.conn, 2031, month), 0)


    def test_annual_contract_and_manual_import(self):
        sid = self.avtal()
        self.conn.execute("UPDATE subscriptions SET cycle='year' WHERE id=?", (sid,))
        add(self.conn, *JAN, "card_sub", "Film Plus", MANUELL, source_ref="1!L2")
        forecast = planning.forecast(self.conn, 2031)
        self.assertEqual([m["bills"] for m in forecast], [MANUELL] + [0] * 11)
        plan = self.kopiera()
        self.assertFalse(plan["rows"])
        self.assertIn("följer betalningsschemat", " ".join(plan["notes"]))
        self.assertEqual(len(planning.preview(self.conn, JAN, (2032, 1))["rows"]), 1)

    def test_contract_starting_later_preserves_current_plan(self):
        self.avtal(start="2031-05-01")
        add(self.conn, *JAN, "card_sub", "Film Plus", MANUELL)
        self.assertEqual([r["budget"] for r in self.kopiera()["rows"]], [MANUELL])


if __name__ == "__main__":
    unittest.main()
