"""Intervall på enskilda abonnemang. Alla uppgifter är fiktiva."""
import unittest

from app import backup, calc, db, planning, subs
from tests.helpers import ServerMixin, TempDataMixin, kr
from tests.test_calc import add


class Periods(ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c.setup()

    def request(self, verb, url, status=200, **body):
        code, result, _ = self.c.req(verb, "/api/" + url, body or None)
        self.assertEqual(code, status, result)
        return result

    def change(self, row, cycle, status=200, **data):
        return self.request("PATCH", f"items/{row['id']}", status, cycle=cycle,
                            period_revision=row["period"]["revision"], **data)

    def test_imported_paid_yearly(self):
        add(self.conn, 2031, 12, "card_sub", "Film", kr(840), paid=1, actual=kr(803),
            source_ref="12!L2", method="autogiro", due_date="2031-12-29")
        d = self.request("GET", "month/2031/12")
        updated = self.change(d["items"][0], "year")
        row = updated["items"][0]
        self.assertEqual(updated["summary"], d["summary"])
        self.assertEqual((row["source_ref"], row["actual"], row["paid"]), ("12!L2", kr(803), 1))
        self.assertEqual(row["period"]["cycle"], "year")
        self.assertEqual([m["bills"] for m in planning.forecast(self.conn, 2032)], [0]*11+[kr(840)])
        self.assertEqual(calc.sync_subscriptions(self.conn, 2031, 12), 0)
        self.assertEqual(planning.preview(self.conn, (2031, 12), (2032, 1))["rows"], [])
        plan = planning.preview(self.conn, (2031, 12), (2032, 12))
        planning.apply(self.conn, plan)
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, 12), 0)
        [new] = calc.load_month(self.conn, 2032, 12)[1]
        self.assertEqual((new["due_date"], new["method"], new["budget"], new["actual"], new["paid"]),
                         ("2032-12-29", "autogiro", kr(840), None, 0))

    def test_new_and_change_from_a_later_month(self):
        first = self.request("POST", "items", year=2031, month=8, kind="card_sub", cycle="halfyear",
                             label="Film", budget=kr(600), method="kreditkort", due_date="2031-08-31")
        self.assertEqual(subs.comparable_monthly("halfyear", kr(600)), kr(100))
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, 2), 1)
        [feb] = self.request("GET", "month/2032/2")["items"]
        self.assertEqual(feb["due_date"], "2032-02-29")
        self.assertEqual(feb["method"], "kreditkort")
        self.assertEqual(list(planning.charges(self.conn, (2032, 8), []))[0]["due_date"], "2032-08-31")
        later = self.change(feb, "quarter", budget=kr(230))["items"][0]
        self.assertEqual(later["period"]["cycle"], "quarter")
        earlier = self.request("GET", "month/2031/8")["items"][0]
        self.assertEqual(earlier["revision"], first["items"][0]["revision"])
        self.assertEqual(earlier["period"]["cycle"], "halfyear")
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, 2), 0)
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, 5), 1)
        [may] = self.request("GET", "month/2032/5")["items"]
        self.assertEqual(may["budget"], kr(230))
        self.change(may, "once")
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, 8), 0)

    def test_regular_once_and_month(self):
        row = self.request("POST", "items", year=2031, month=8, kind="card_sub", cycle="once",
                           label="Film", budget=kr(92))["items"][0]
        self.assertEqual(planning.preview(self.conn, (2031, 8), (2031, 9))["rows"], [])
        self.change(row, "month")
        self.assertEqual(len(planning.preview(self.conn, (2031, 8), (2031, 9))["rows"]), 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0], 0)

    def test_price_and_existing_imported_month(self):
        add(self.conn, 2031, 7, "card_sub", "Film", kr(85), source_ref="7!L2", paid=1)
        july = self.request("GET", "month/2031/7")["items"][0]
        self.change(july, "halfyear")
        add(self.conn, 2032, 1, "card_sub", "Film", kr(68), paid=1, source_ref="1!L2")
        self.assertEqual(calc.sync_subscriptions(self.conn, 2032, 1), 0)
        [jan] = self.request("GET", "month/2032/1")["items"]
        self.assertEqual(jan["period"]["cycle"], "halfyear")
        self.assertEqual((jan["budget"], jan["paid"]), (kr(68), 1))
        self.conn.execute("UPDATE sub_prices SET amount=?", (kr(112),))
        self.change(jan, "year", status=409, budget=kr(99))
        self.assertEqual(self.conn.execute("SELECT amount FROM sub_prices").fetchone()[0], kr(112))

    def test_stale_schedule_and_rollback(self):
        row = self.request("POST", "items", year=2031, month=8, kind="card_sub", cycle="year",
                           label="Film", budget=kr(450))["items"][0]
        self.conn.execute("UPDATE subscriptions SET cycle='quarter'")
        self.change(row, "halfyear", status=409, paid=True)
        self.assertEqual(self.conn.execute("SELECT paid FROM items").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT cycle FROM subscriptions").fetchone()[0], "quarter")
        self.request("POST", "items", 409, year=2031, month=8, kind="card_sub", cycle="year",
                     label="  FILM ", budget=kr(450))
        for extra in (dict(cycle="okänd"), dict(cycle="year", due_date="2031-10-01"),
                      dict(cycle="quarter", budget=0)):
            self.request("POST", "items", 400, year=2031, month=8, kind="card_sub", label="Tidning",
                         **{"budget": kr(90), **extra})
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0], 1)


class Upgrade(TempDataMixin, unittest.TestCase):
    def test_schema2_links_and_prices(self):
        c = self.conn
        c.execute("UPDATE meta SET value='2' WHERE key='schema_version'")
        c.execute("DROP TABLE subscriptions")
        c.execute(db.SUBSCRIPTIONS.format(table="subscriptions").replace("'halfyear',", ""))
        c.execute("INSERT INTO subscriptions(id,name,cycle,start_date) VALUES(7,'Film','year','2030-01-15')")
        c.execute("INSERT INTO sub_prices(sub_id,valid_from,amount) VALUES(7,'2030-01-15',90000)")
        add(c, 2030, 1, "card_sub", "Film", kr(900), subscription_id=7, paid=1)
        db.init_db()
        db.init_db()
        self.assertEqual(len(backup.list_backups()), 1)
        self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(tuple(c.execute("SELECT paid,subscription_id FROM items").fetchone()), (1, 7))
        self.assertEqual(tuple(c.execute("SELECT amount,sub_id FROM sub_prices").fetchone()), (90000, 7))
        c.execute("UPDATE subscriptions SET cycle='halfyear'")
        self.assertEqual(calc.sync_subscriptions(c, 2030, 7), 1)
