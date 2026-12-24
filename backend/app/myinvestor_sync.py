"""MyInvestor sync. MyInvestor is the source of truth for the funds it holds:

- every fund it reports gets an Investment (created if missing, matched by ISIN);
- each such Investment's aportaciones/ventas are rebuilt from MyInvestor's full order
  history (manual ones for that fund are replaced), so units always match MyInvestor;
- current_price = MyInvestor's valor liquidativo.

Funds the app tracks elsewhere (ISIN unknown to MyInvestor) are never touched.
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from . import investment_logic, models
from .enablebanking import _movement
from .myinvestor_client import MyInvestorClient

HISTORY_START = date(2018, 1, 1)  # MyInvestor opened in 2018; nothing older exists
UNITS_TOLERANCE = 0.001
SETTLEMENT_DAYS = 30  # MyInvestor positions only drop executed sales (and traspasos) once they settle
CASH_TYPES = {
    "INVESTMENT_FUNDS_SUBSCRIPTION": 1,
    "INVESTMENT_FUNDS_SUBSCRIPTION_SF": 1,
    "INVESTMENT_FUND_REIMBURSEMENT": -1,
    "INVESTMENT_FUND_REIMBURSEMENT_SF": -1,
}  # paid from / back to the cash account; INTERNAL_TRANSFER_* and switches move fund to fund
CASH_MOVEMENTS_FROM = date(2026, 11, 27)  # contributions before this were entered by hand
CASH_MATCH_DAYS = 5
DETAIL_WORKERS = 8  # one detail request per order; sequential took minutes with a long history

FUND_SIGN = {
    "INVESTMENT_FUNDS_SUBSCRIPTION": 1,
    "INVESTMENT_FUNDS_SUBSCRIPTION_SF": 1,
    "INTERNAL_TRANSFER_SUBSCRIPTION": 1,
    "EXTERNAL_TRANSFER_SUBSCRIPTION": 1,
    "IIC_SWITCH_REGISTRATION": 1,
    "INVESTMENT_FUND_REIMBURSEMENT": -1,
    "INVESTMENT_FUND_REIMBURSEMENT_SF": -1,
    "INTERNAL_TRANSFER_REIMBURSEMENT": -1,
    "EXTERNAL_TRANSFER_REIMBURSEMENT": -1,
    "IIC_SWITCH_DEREGISTRATION": -1,
}
FUND_CATEGORIES = ("INDEXED_FUND", "FUND")


# ---- fetch (network) ----


def fetch(client: MyInvestorClient, today: date) -> tuple[list[dict], list[dict]]:
    """(positions, executed fund orders with details) across every securities account."""
    positions, pending = [], []
    for sec in client.security_accounts():
        sec_id = sec["accountId"]
        investments = client.security_account_details(sec_id).get("securitiesAccountInvestments") or {}
        for category in FUND_CATEGORIES:
            positions += (investments.get(category) or {}).get("investmentList") or []
        for order in client.fund_orders(sec_id, HISTORY_START, today):
            status = str(order.get("status") or order.get("orderStatus") or "").upper()
            if status == "COMPLETE" and order.get("operationType") in FUND_SIGN:
                pending.append((sec_id, order))
    with ThreadPoolExecutor(DETAIL_WORKERS) as pool:
        details = pool.map(lambda p: client.fund_order_details(p[0], p[1]["reference"]), pending)
        orders = [{**order, "details": d} for (_, order), d in zip(pending, details)]
    return positions, orders


# ---- mapping (pure) ----


Flow = tuple[date, float, float]  # (date, signed units, signed amount)


def executed(order: dict) -> Flow:
    """Execution date, signed units and signed gross amount, summing partial executions."""
    d = order["details"]
    when = d.get("executionDate") or d.get("orderDate") or order["orderDate"]
    shares = float(d.get("executedShares") or 0)
    amount = float(d.get("grossAmountOperationFundCurrency") or 0)
    ops = [op for op in d.get("relatedOperations") or [] if op]
    if ops:
        when = ops[0].get("executionDate") or when
        shares = sum(float(op.get("executedShares") or 0) for op in ops) or shares
        amount = sum(float(op.get("grossAmountOperationFundCurrency") or 0) for op in ops) or amount
    sign = FUND_SIGN[order["operationType"]]
    return date.fromisoformat(str(when)[:10]), round(sign * shares, 6), round(sign * amount, 2)


def _isin(raw) -> str:
    return str(raw or "").strip().upper()


def settled(flows: list[Flow], shares: float, today: date) -> list[Flow]:
    """Leave out recent sales MyInvestor's position doesn't reflect yet, so money in a
    traspaso stays counted in the fund it left until it lands in the next one."""
    units = sum(u for _, u, _ in flows)
    if abs(units - shares) <= UNITS_TOLERANCE:
        return flows
    recent = [f for f in flows if f[1] < 0 and (today - f[0]).days < SETTLEMENT_DAYS]
    # ponytail: all-or-nothing; one settled and one unsettled sale still shows as a mismatch
    if recent and abs(units - sum(f[1] for f in recent) - shares) <= UNITS_TOLERANCE:
        return [f for f in flows if f not in recent]
    return flows


def _flows(inv: models.Investment) -> list[Flow]:
    return sorted((t.date, round(t.units, 6), round(t.amount, 2)) for t in inv.transactions if t.kind == "flow")


# ---- apply (writes) ----


def _default_account(db: Session, isins: set[str]) -> str | None:
    """Cuenta for a newly created fund: the one most of the other MyInvestor funds sit in."""
    accounts = Counter(inv.account for inv in db.query(models.Investment) if inv.account and _isin(inv.isin) in isins)
    return accounts.most_common(1)[0][0] if accounts else None


def _set_price(inv: models.Investment, price: float, today: date) -> None:
    inv.current_price, inv.price_updated_at = price, datetime.utcnow()
    snap = next((s for s in inv.snapshots if s.date == today), None)
    if snap:
        snap.price = price
    else:
        inv.snapshots.append(models.PriceSnapshot(date=today, price=price))


def apply(db: Session, positions: list[dict], orders: list[dict], today: date, backup) -> dict:
    """Make the app match MyInvestor. `backup()` runs once, before the first change that
    replaces existing transactions; if it raises, nothing has been written."""
    by_isin = {_isin(inv.isin): inv for inv in db.query(models.Investment) if inv.isin}
    position_isins = {_isin(p.get("isin")) for p in positions} - {""}
    wanted: dict[str, list[Flow]] = {}
    for o in orders:
        wanted.setdefault(_isin(o.get("isin")), []).append(executed(o))
    for p in positions:
        isin = _isin(p.get("isin"))
        wanted[isin] = settled(sorted(wanted.get(isin, [])), float(p.get("shares") or 0), today)

    synced_isins = sorted(position_isins | (set(wanted) & set(by_isin)))
    changes = {i: sorted(wanted.get(i, [])) for i in synced_isins if i not in by_isin or _flows(by_isin[i]) != sorted(wanted.get(i, []))}
    if any(i in by_isin and _flows(by_isin[i]) for i in changes):
        backup()

    created = []
    account = _default_account(db, position_isins | set(wanted))
    for p in positions:
        isin = _isin(p.get("isin"))
        if isin and isin not in by_isin:
            by_isin[isin] = models.Investment(name=(p.get("investmentName") or isin).strip(), type="fondo_inversion", isin=isin, account=account)
            db.add(by_isin[isin])
            created.append(by_isin[isin].name)

    for isin, flows in changes.items():
        inv = by_isin[isin]
        for t in [t for t in inv.transactions if t.kind == "flow"]:
            inv.transactions.remove(t)
        for when, units, amount in flows:
            inv.transactions.append(models.InvestmentTransaction(date=when, units=units, amount=amount, kind="flow", note="MyInvestor"))

    prices = 0
    for p in positions:
        inv = by_isin.get(_isin(p.get("isin")))
        price = float(p.get("originCurrencyLiquidationValue") or 0)
        # ponytail: only EUR-quoted funds get a price; convert with /investments/fx if a non-EUR fund shows up
        if inv and (p.get("liquidationValueCurrency") or "EUR") == "EUR" and price > 0:
            _set_price(inv, price, today)
            prices += 1

    mismatches, held = [], {}
    for p in positions:
        isin = _isin(p.get("isin"))
        inv, shares = by_isin[isin], float(p.get("shares") or 0)
        units = investment_logic.holding_stats(inv.current_price, inv.transactions)["units_held"]
        if abs(units - shares) <= UNITS_TOLERANCE:
            held[isin] = float(p.get("initialInvestment") or 0)
        else:
            mismatches.append(f"{inv.name}: app {units:.4f} / MyInvestor {shares:.4f}")
    for isin in synced_isins:
        by_isin[isin].cost_basis = held.get(isin)  # sold out or mismatched -> None: replayed average cost

    cash = cash_movements(db, orders, {i: by_isin[i].account for i in synced_isins if by_isin[i].account})

    db.commit()
    return {
        "funds": len(synced_isins),
        "created": created,
        "rebuilt": len(changes),
        "prices": prices,
        "mismatches": mismatches,
        "cash_movements": cash,
    }


def _cash_account(db: Session, securities: str) -> str | None:
    """The account contributions to `securities` usually come from (CAR MyInvestor)."""
    accounts = {c.name for c in db.query(models.Category).filter(models.Category.type.in_(models.ACCOUNT_TYPES))}
    origins = Counter(
        m.origin for m in db.query(models.Movement).filter_by(destination=securities, status=models.MovementStatus.done) if m.origin in accounts
    )
    return origins.most_common(1)[0][0] if origins else None


def cash_movements(db: Session, orders: list[dict], account_by_isin: dict[str, str]) -> int:
    """One Movement per order day between the cash account and the securities account for
    purchases paid from cash (and reimbursements back to it), unless one is already there."""
    days: dict[tuple[str, date], float] = {}
    for o in orders:
        account = account_by_isin.get(_isin(o.get("isin")))
        day = date.fromisoformat(str(o.get("orderDate"))[:10])
        if account and o.get("operationType") in CASH_TYPES and day >= CASH_MOVEMENTS_FROM:
            days[(account, day)] = days.get((account, day), 0) + abs(executed(o)[2]) * CASH_TYPES[o["operationType"]]
    created = 0
    for (securities, day), net in sorted(days.items()):
        cash = _cash_account(db, securities)
        if not cash or abs(net) < 0.01:
            continue
        origin, destination = (cash, securities) if net > 0 else (securities, cash)
        amount = round(abs(net), 2)
        near = db.query(models.Movement).filter(
            models.Movement.origin == origin,
            models.Movement.destination == destination,
            models.Movement.date.between(day - timedelta(days=CASH_MATCH_DAYS), day + timedelta(days=CASH_MATCH_DAYS)),
        )
        if any(abs(m.amount - amount) < 0.01 for m in near):
            continue
        concept = f"{'Inversión' if net > 0 else 'Reembolso'} {day:%d/%m/%Y}"
        missing = round(amount - sum(m.amount for m in near if m.date == day and m.concept == concept), 2)
        if missing >= 0.01:  # orders of that day still in progress last time land as a second movement
            db.add(_movement(concept, day, missing, origin, destination))
            created += 1
    return created
