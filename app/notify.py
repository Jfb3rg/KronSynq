"""Aviseringar för Home Assistant och Telegram – endast lokal förhandsvisning.

Inga verkliga utskick görs. Förhandsvisningen visar exakt vilka meddelanden och vilken nyttolast
som skulle skickas, med hemliga värden maskerade.
"""
import datetime as dt

from . import calc, money, subs
from .db import get_setting


def upcoming(conn, today=None, days=None):
    today = today or dt.date.today()
    days = int(days if days is not None else get_setting(conn, "notify_days_before", "3") or 3)
    until = today + dt.timedelta(days=days)
    out = []
    for r in conn.execute("SELECT i.label, i.budget, i.actual, i.due_date, i.kind, i.method FROM items i "
                          "WHERE i.paid=0 AND i.due_date IS NOT NULL AND i.due_date BETWEEN ? AND ? "
                          "ORDER BY i.due_date", (today.isoformat(), until.isoformat())):
        item = dict(r)
        amt = calc.eff(item)
        if not amt or calc.direct_debit(item) or calc.is_credit_purchase(item):
            continue
        out.append({"date": r["due_date"], "text": f"{r['label']} {money.fmt(amt)} förfaller {r['due_date']}"})
    for s in conn.execute("SELECT * FROM subscriptions"):
        s = dict(s)
        dl = subs.cancel_deadline(s, today)
        if dl and today <= dl <= until:
            out.append({"date": dl.isoformat(), "text": f"Sista dag att säga upp {s['name']}: {dl.isoformat()}"})
        n = subs.next_charge(s, today)
        if n and today <= n <= until:
            # Engång och livstid förnyas aldrig. Den första debiteringen är inte heller en förnyelse.
            verb = ("debiteras en gång" if s["cycle"] in ("once", "lifetime")
                    else "debiteras första gången" if n == subs.parse_date(s["start_date"]) else "förnyas")
            out.append({"date": n.isoformat(), "text": f"{s['name']} {verb} {n.isoformat()}"})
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
