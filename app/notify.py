"""Aviseringar för Home Assistant och Telegram – endast lokal förhandsvisning.

Inga verkliga utskick görs. Förhandsvisningen visar exakt vilka meddelanden och vilken nyttolast
som skulle skickas, med hemliga värden maskerade.
"""
import datetime as dt

from . import calc, money, sub_status, subs
from .db import get_setting


def _verb(sub, charge):
    # Engång och livstid förnyas aldrig. Den första debiteringen är inte heller en förnyelse.
    if sub["cycle"] in sub_status.SINGLE:
        return "debiteras en gång"
    return "debiteras första gången" if charge == subs.parse_date(sub["start_date"]) else "förnyas"


def _charge_notice(sub, charge, rows, today):
    """Besked om en schemalagd debitering som (dag, text), eller None när månadens rad redan säger allt."""
    if not rows:
        return charge, f"{sub['name']} {_verb(sub, charge)} {charge.isoformat()}"
    # Flera rader för samma debitering är ändå en händelse. Den första som återstår avgör.
    for row in rows:
        amount = calc.eff(row)
        debit = calc.debit_status(row, row, today.isoformat())
        due = subs.parse_date(row["due_date"]) if row["due_date"] else charge
        if not amount or row["paid"]:
            continue
        if calc.payment_state(row, debit) == "unpaid":
            if row["due_date"]:
                return None  # Månadsraden ger redan ett besked på sin förfallodag.
            return due, f"{row['label']} {money.fmt(amount)} förfaller {due.isoformat()}"
        if debit == "recorded" or (debit is None and row["actual"] is not None):
            continue
        # Autogiro och kreditköp betalas inte för hand. En flyttad dag är dragningsdag, inte förnyelsedag.
        verb = _verb(sub, charge) if due == charge else "debiteras"
        return due, f"{sub['name']} {verb} {due.isoformat()}"
    return None


def upcoming(conn, today=None, days=None):
    today = today or dt.date.today()
    days = int(days if days is not None else get_setting(conn, "notify_days_before", "3") or 3)
    until = today + dt.timedelta(days=days)
    out = []
    for r in conn.execute("SELECT i.*, m.year, m.month FROM items i JOIN months m ON m.id=i.month_id "
                          "WHERE i.due_date BETWEEN ? AND ? ORDER BY i.due_date, i.id",
                          (today.isoformat(), until.isoformat())):
        item = dict(r)
        # Samma betalstatus som i Månad. Inkomster, avsättningar, autogiro och kreditköp är inget att betala själv.
        if calc.payment_state(item, calc.debit_status(item, item, today.isoformat())) == "unpaid":
            out.append({"date": r["due_date"],
                        "text": f"{r['label']} {money.fmt(calc.eff(item))} förfaller {r['due_date']}"})
    found = sub_status.rows_by_charge(conn)
    # En registrerad rad kan ha flyttats till en dag utanför schemats egen månad.
    margin = dt.timedelta(days=62)
    for s in conn.execute("SELECT * FROM subscriptions"):
        s = dict(s)
        # Utan uppsägningstid är fristen samma dag som förnyelsen och samma händelse.
        dl = subs.cancel_deadline(s, today) if s["notice_days"] else None
        if dl and today <= dl <= until:
            out.append({"date": dl.isoformat(), "text": f"Sista dag att säga upp {s['name']}: {dl.isoformat()}"})
        for charge in subs.charge_dates(s, today - margin, until + margin):
            notice = _charge_notice(s, charge, sub_status.rows_for(found, s, charge), today)
            if notice and today <= notice[0] <= until:
                out.append({"date": notice[0].isoformat(), "text": notice[1]})
    out.sort(key=lambda x: x["date"])
    return out


def preview(conn, today=None):
    msgs = upcoming(conn, today)
    body = "\n".join(m["text"] for m in msgs) or "Inga förfallodagar inom perioden."
    ha_url = get_setting(conn, "notify_ha_url", "") or "https://automation.example"
    entity = get_setting(conn, "notify_ha_entity", "notify.mobilen") or "notify.mobilen"
    service = entity.replace(".", "/", 1)
    chat = get_setting(conn, "notify_tg_chat", "") or "<chat-id>"
    return {
        "dry_run": True,
        "note": "Förhandsvisning – inga meddelanden skickas.",
        "messages": msgs,
        "home_assistant": {
            "enabled": get_setting(conn, "notify_ha_enabled", "0") == "1",
            "method": "POST", "url": f"{ha_url.rstrip('/')}/api/services/{service}",
            "headers": {"Authorization": "Bearer ••••••", "Content-Type": "application/json"},
            "json": {"title": "KronSynq", "message": body},
        },
        "telegram": {
            "enabled": get_setting(conn, "notify_tg_enabled", "0") == "1",
            "method": "POST", "url": "https://api.telegram.org/bot••••••/sendMessage",
            "json": {"chat_id": chat, "text": "KronSynq\n" + body},
        },
    }
