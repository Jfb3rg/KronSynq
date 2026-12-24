"""Reserver per kalenderår. Bara registrerade rader påverkar planen."""

from . import calc


def overview(conn, account, year, month):
    ledger = calc.account_ledger(conn, account["id"], calendar_year=year)
    rows = ledger["rows"]
    current = rows[month - 1]
    annual = account["annual_cost"]
    if annual is None:
        annual = sum(row["paid"] for row in rows)
    recurring = conn.execute(
        "SELECT COALESCE(SUM(i.budget),0) FROM items i JOIN months m ON m.id=i.month_id "
        "WHERE i.account_id=? AND i.kind='reserve_alloc' AND i.recurring AND m.year=? AND m.month=?",
        (account["id"], year, month),
    ).fetchone()[0]
    return dict(current=current, plan=rows, annual=annual, monthly=(annual + 11) // 12,
                margin=12 * recurring - annual)
