"""Meddelandetext i aviseringarnas förhandsvisning. Endast fiktiva data och inga utskick."""
import datetime as dt
from unittest import mock

from app import notify
from tests.helpers import ServerMixin, TempDataMixin, kr, unittest

D = dt.date
CHARGE = D(2031, 3, 20)
SINGLE = ("once", "lifetime")
RECURRING = ("month", "quarter", "year")


def add_sub(conn, name, cycle, start=CHARGE, **extra):
    row = {"name": name, "cycle": cycle, "start_date": start.isoformat(), **extra}
    cur = conn.execute(f"INSERT INTO subscriptions({','.join(row)}) VALUES({','.join('?' * len(row))})",
                       tuple(row.values()))
    conn.execute("INSERT INTO sub_prices(sub_id, valid_from, amount, currency) VALUES(?,?,?,'SEK')",
                 (cur.lastrowid, start.isoformat(), kr(1200)))
    conn.commit()
    return cur.lastrowid


class NotificationTextTest(TempDataMixin, unittest.TestCase):
    def texts(self, today, days=3):
        return [m["text"] for m in notify.upcoming(self.conn, today, days)]

    def test_single_charge_is_not_called_renewal(self):
        for cycle in SINGLE:
            add_sub(self.conn, f"Fiktiv {cycle}", cycle)
        for today in (D(2031, 3, 17), CHARGE):  # första dagen i perioden och själva debiteringsdagen
            with self.subTest(today=today):
                self.assertEqual(sorted(self.texts(today)), [
                    "Fiktiv lifetime debiteras en gång 2031-03-20",
                    "Fiktiv once debiteras en gång 2031-03-20",
                ])

    def test_single_charge_is_silent_outside_its_only_date(self):
        for cycle in SINGLE:
            add_sub(self.conn, f"Fiktiv {cycle}", cycle)
        # Före perioden, dagen efter, samt en månad, ett kvartal och ett år senare.
        for today in (D(2031, 3, 16), D(2031, 3, 21), D(2031, 4, 18), D(2031, 6, 18), D(2032, 3, 18)):
            with self.subTest(today=today):
                self.assertEqual(self.texts(today), [])

    def test_single_charge_across_new_year(self):
        add_sub(self.conn, "Fiktiv licens", "lifetime", D(2032, 1, 1))
        self.assertEqual(self.texts(D(2031, 12, 30)), ["Fiktiv licens debiteras en gång 2032-01-01"])
        self.assertEqual(self.texts(D(2032, 12, 30)), [])

    def test_recurring_charge_still_renews(self):
        for cycle in RECURRING:
            add_sub(self.conn, f"Fiktiv {cycle}", cycle, D(2030, 3, 20))
        texts = [t for t in self.texts(D(2031, 3, 18)) if not t.startswith("Sista dag att säga upp")]
        self.assertEqual(sorted(texts), [
            "Fiktiv month förnyas 2031-03-20",
            "Fiktiv quarter förnyas 2031-03-20",
            "Fiktiv year förnyas 2031-03-20",
        ])

    def test_preview_uses_same_text_in_both_channels_without_network(self):
        add_sub(self.conn, "Fiktiv engång", "once")
        add_sub(self.conn, "Fiktiv livstid", "lifetime")
        with mock.patch("socket.socket", side_effect=AssertionError("nätanrop i förhandsvisning")):
            p = notify.preview(self.conn, D(2031, 3, 18))
        self.assertIs(p["dry_run"], True)
        for body in (p["home_assistant"]["json"]["message"], p["telegram"]["json"]["text"]):
            self.assertIn("Fiktiv engång debiteras en gång 2031-03-20", body)
            self.assertIn("Fiktiv livstid debiteras en gång 2031-03-20", body)
            self.assertNotIn("förnyas", body)


class NotificationApiTextTest(ServerMixin, unittest.TestCase):
    def test_preview_endpoint(self):
        self.c.setup()
        add_sub(self.conn, "Fiktiv engång", "once")
        add_sub(self.conn, "Fiktiv månad", "month", D(2031, 2, 20))
        s, d, _ = self.c.req("GET", "/api/notify/preview?today=2031-03-20")
        self.assertEqual(s, 200, d)
        self.assertIs(d["dry_run"], True)
        texts = [m["text"] for m in d["messages"]]
        self.assertIn("Fiktiv engång debiteras en gång 2031-03-20", texts)
        self.assertIn("Fiktiv månad förnyas 2031-03-20", texts)


if __name__ == "__main__":
    unittest.main()
