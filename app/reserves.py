"""Reserver per konto. Avstämning gäller vid månadens slut."""

from . import calc


def overview(conn, account, year, month):
    aid = account["id"]
    ledger = calc.account_ledger(conn, aid)
    known = {(r["year"], r["month"]): r for r in ledger["rows"]}
    current = known.get((year, month), {})
    balance = current.get("closing")
    recurring = {}
    for y, m, amount in conn.execute(
        "SELECT mo.year,mo.month,SUM(CASE WHEN i.recurring THEN i.budget ELSE 0 END) "
        "FROM months mo LEFT JOIN items i ON i.month_id=mo.id AND i.account_id=? "
        "AND i.kind='reserve_alloc' GROUP BY mo.id",
        (aid,),
    ):
        recurring[y, m] = amount
    plan = []
    upcoming = 0
    contribution = recurring.get((year, month), 0)
    for n in range(1, 13):
        y, index = divmod(year * 12 + month - 1 + n, 12)
        key = (y, index + 1)
        if key in recurring:
            contribution = recurring[key]
        row = known.get(key, {})
        added = row.get("added", contribution)
        paid = row.get("paid", 0)
        upcoming += paid
        if balance is not None:
            balance += added - paid
        if row.get("check") is not None:
            balance = row["check"]
        plan.append(
            dict(
                year=y,
                month=index + 1,
                added=added,
                paid=paid,
                closing=balance,
                estimate=key not in recurring,
            )
        )
    annual = account["annual_cost"]
    if annual is None:
        annual = upcoming
    return dict(
        current=current,
        plan=plan,
        annual=annual,
        monthly=(annual + 11) // 12,
        margin=12 * recurring.get((year, month), 0) - annual,
    )
