"""Kraken Pro sync. Kraken is the source of truth for the crypto it holds:

- every asset with a balance gets an Investment (type criptomoneda, matched by name: BTC, ETH…);
- each such Investment's aportaciones/ventas are rebuilt from Kraken's ledger (EUR trades and
  instant buys/sells, fees included; staking/earn rewards as units at zero cost);
- current_price = Kraken's last EUR trade price;
- the EUR cash at Kraken is one more Investment, "EUR" at price 1, rebuilt from every EUR ledger
  entry (deposits, withdrawals, trade legs). A purchase moves euros from "EUR" to the crypto, so
  capital invertido stays = EUR put into Kraken, and the account's value includes the idle cash;
- fees are not part of an asset's cost (same as Kraken's own base de coste): each one is a
  kind="fee" transaction on the asset it was paid for (deposit/withdrawal fees on "EUR"), which
  holding_stats counts as comisiones and takes off plusvalía.

Crypto the app tracks elsewhere (no Kraken balance or ledger entry) is never touched.
Talks only to api.kraken.com with a read-only key (Consulta + órdenes cerradas + libro mayor).
"""

import base64
import hashlib
import hmac
import time
import urllib.parse
from collections import Counter, defaultdict
from datetime import date, datetime

import requests
from sqlalchemy.orm import Session

from . import investment_logic, investment_movements, models

BASE_URL = "https://api.kraken.com"
TIMEOUT = 30
LEDGER_PAGE = 50  # Kraken's fixed page size for Ledgers
RATE_LIMIT_RETRIES = 6
UNITS_TOLERANCE = 1e-6
DUST = 1e-8
FIAT = {"EUR", "USD", "GBP", "CHF", "CAD", "JPY", "AUD"}
PAIRED_TYPES = {"trade", "spend", "receive"}
RENAMES = {"XBT": "BTC", "XDG": "DOGE", "ETH2": "ETH"}
CASH = "EUR"
LEGACY_FEES = "COMISIONES KRAKEN"  # standalone fee holding from an earlier version of this sync, removed on sync


class KrakenError(Exception):
    pass


def sign(path: str, postdata: str, nonce: str, secret: str) -> str:
    message = path.encode() + hashlib.sha256((nonce + postdata).encode()).digest()
    return base64.b64encode(hmac.new(base64.b64decode(secret), message, hashlib.sha512).digest()).decode()


def asset_name(raw: str) -> str:
    """Kraken asset code -> ticker. XXBT/XBT.F/XBT.M -> BTC, ZEUR -> EUR, ETH2.S -> ETH."""
    code = raw.upper().split(".")[0]
    # ponytail: legacy X/Z prefix only on 4-letter codes; a real 4-letter ticker starting with X/Z would be misread
    if len(code) == 4 and code[0] in "XZ":
        code = code[1:]
    return RENAMES.get(code, code)


def kraken_code(name: str) -> str:
    return {v: k for k, v in RENAMES.items() if k != "ETH2"}.get(name, name)


class KrakenClient:
    def __init__(self, key: str, secret: str, session=None, sleep=time.sleep):
        self._key, self._secret = key, secret
        self._http = session or requests.Session()
        self._sleep = sleep
        self._nonce = 0

    def _call(self, send):
        for attempt in range(RATE_LIMIT_RETRIES):
            body = send().json()
            errors = body.get("error") or []
            if not errors:
                return body["result"]
            if not any("Rate limit" in e for e in errors) or attempt == RATE_LIMIT_RETRIES - 1:
                raise KrakenError(", ".join(errors))
            self._sleep(5)

    def private(self, method: str, **params) -> dict:
        path = f"/0/private/{method}"

        def send():
            self._nonce = max(self._nonce + 1, int(time.time() * 1000))
            postdata = urllib.parse.urlencode({"nonce": str(self._nonce), **params})
            headers = {
                "API-Key": self._key,
                "API-Sign": sign(path, postdata, str(self._nonce), self._secret),
                "Content-Type": "application/x-www-form-urlencoded",
            }
            return self._http.post(BASE_URL + path, data=postdata, headers=headers, timeout=TIMEOUT)

        return self._call(send)

    def public(self, method: str, **params) -> dict:
        return self._call(lambda: self._http.get(f"{BASE_URL}/0/public/{method}", params=params, timeout=TIMEOUT))

    def ledger(self) -> list[dict]:
        entries, ofs = {}, 0
        while True:
            page = self.private("Ledgers", ofs=ofs)
            entries.update(page.get("ledger") or {})
            ofs += LEDGER_PAGE
            if not page.get("ledger") or ofs >= int(page.get("count") or 0):
                return list(entries.values())

    def eur_price(self, name: str) -> float | None:
        try:
            result = self.public("Ticker", pair=f"{kraken_code(name)}EUR")
        except KrakenError:
            return None  # no EUR market for this asset
        ticker = next(iter(result.values()), None)
        return float(ticker["c"][0]) if ticker else None


def fetch(client: KrakenClient) -> tuple[dict[str, float], list[dict], dict[str, float]]:
    """(units per crypto, ledger entries, EUR price per crypto)."""
    balances: dict[str, float] = defaultdict(float)
    for raw, amount in client.private("Balance").items():
        name = asset_name(raw)
        if name not in FIAT or name == CASH:
            balances[name] += float(amount)
    held = {k: v for k, v in balances.items() if v > DUST}
    ledger = client.ledger()
    names = set(held) | {asset_name(e["asset"]) for e in ledger} - FIAT
    prices = {n: p for n in sorted(names) if (p := client.eur_price(n))}
    return held, ledger, {**prices, CASH: 1.0}


# ---- mapping (pure) ----

Flow = tuple[date, float, float, str]  # (date, signed units, signed amount, kind: "flow" | "fee")


def _day(entry: dict) -> date:
    return datetime.utcfromtimestamp(float(entry["time"])).date()


def flows(ledger: list[dict]) -> tuple[dict[str, list[Flow]], list[str]]:
    """Aportaciones and comisiones per asset from the ledger, plus what couldn't be mapped."""
    out: dict[str, list[Flow]] = defaultdict(list)
    fees: dict[tuple[str, date], float] = defaultdict(float)
    cash: dict[date, float] = defaultdict(float)
    skipped: list[str] = []
    by_ref: dict[str, list[dict]] = defaultdict(list)
    for e in ledger:
        name, fee = asset_name(e["asset"]), float(e.get("fee") or 0)
        if name == CASH:
            cash[_day(e)] += float(e["amount"]) - fee
        if e.get("type") in PAIRED_TYPES:
            by_ref[e["refid"]].append(e)
        elif name == CASH:
            fees[(CASH, _day(e))] += fee  # deposit/withdrawal fee
        elif e.get("type") == "staking" or (e.get("type") == "earn" and e.get("subtype") == "reward"):
            units = float(e["amount"]) - fee
            if name not in FIAT and abs(units) > DUST:
                out[name].append((_day(e), round(units, 8), 0.0, "flow"))

    for refid, legs in by_ref.items():
        fiat = [l for l in legs if asset_name(l["asset"]) in FIAT]
        crypto = [l for l in legs if asset_name(l["asset"]) not in FIAT]
        if len(crypto) != 1 or len(fiat) != 1 or asset_name(fiat[0]["asset"]) != CASH:
            pair = "/".join(sorted(asset_name(l["asset"]) for l in legs))
            skipped.append(f"Operación {refid} ({pair}) no es contra EUR: no se ha importado")
            continue
        c, f = crypto[0], fiat[0]
        name, crypto_fee = asset_name(c["asset"]), float(c.get("fee") or 0)
        units = float(c["amount"]) - crypto_fee
        fee_eur = crypto_fee * abs(float(f["amount"]) / float(c["amount"])) if float(c["amount"]) else 0.0
        fees[(name, _day(c))] += float(f.get("fee") or 0) + fee_eur
        amount = -float(f["amount"]) - fee_eur  # trade value without fees
        out[name].append((_day(c), round(units, 8), round(amount, 2), "flow"))

    for day, euros in cash.items():
        if abs(euros) >= 0.005:
            out[CASH].append((day, round(euros, 2), round(euros, 2), "flow"))
    for (name, day), euros in fees.items():
        if euros >= 0.005:
            out[name].append((day, 0.0, round(euros, 2), "fee"))
    return {k: sorted(v) for k, v in out.items()}, skipped


def _flows(inv: models.Investment) -> list[Flow]:
    return sorted((t.date, round(t.units, 8), round(t.amount, 2), t.kind) for t in inv.transactions if t.kind in ("flow", "fee"))


# ---- apply (writes) ----


def _set_price(inv: models.Investment, price: float, today: date) -> None:
    inv.current_price, inv.price_updated_at = price, datetime.utcnow()
    snap = next((s for s in inv.snapshots if s.date == today), None)
    if snap:
        snap.price = price
    else:
        inv.snapshots.append(models.PriceSnapshot(date=today, price=price))


def apply(db: Session, held: dict[str, float], ledger: list[dict], prices: dict[str, float], today: date, backup) -> dict:
    """Make the app's crypto match Kraken. `backup()` runs once, before the first change that
    replaces existing transactions; if it raises, nothing has been written."""
    cryptos = [inv for inv in db.query(models.Investment).filter_by(type="criptomoneda") if not inv.isin]
    by_name = {inv.name.strip().upper(): inv for inv in cryptos}
    wanted, skipped = flows(ledger)

    legacy = by_name.pop(LEGACY_FEES, None)
    synced = sorted(set(held) | (set(wanted) & set(by_name)))
    changes = {n: wanted.get(n, []) for n in synced if n not in by_name or _flows(by_name[n]) != wanted.get(n, [])}
    if legacy or any(n in by_name and _flows(by_name[n]) for n in changes):
        backup()
    if legacy:
        cryptos.remove(legacy)
        db.delete(legacy)

    accounts = Counter(inv.account for inv in cryptos if inv.account)
    account = accounts.most_common(1)[0][0] if accounts else None
    created = []
    for name in synced:
        if name not in by_name:
            by_name[name] = models.Investment(name=name, type="criptomoneda", account=account)
            db.add(by_name[name])
            created.append(by_name[name].name)

    touched: list[date] = [t.date for t in legacy.transactions] if legacy else []
    for name, new in changes.items():
        inv = by_name[name]
        touched += [d for d, *_ in _flows(inv) + new]
        for t in [t for t in inv.transactions if t.kind in ("flow", "fee")]:
            inv.transactions.remove(t)
        for when, units, amount, kind in new:
            inv.transactions.append(models.InvestmentTransaction(date=when, units=units, amount=amount, kind=kind, note="Kraken"))

    updated = 0
    for name in synced:
        if name in prices:
            _set_price(by_name[name], prices[name], today)
            updated += 1

    mismatches = list(skipped)
    for name in synced:
        units = investment_logic.holding_stats(by_name[name].current_price, by_name[name].transactions)["units_held"]
        if abs(units - held.get(name, 0.0)) > UNITS_TOLERANCE:
            mismatches.append(f"{name}: app {units:.8f} / Kraken {held.get(name, 0.0):.8f}")

    db.flush()
    start = min(touched, default=today)
    investment_movements.sync_month(db, start.year, start.month)  # la plusvalía depende de lo aportado y del precio
    db.commit()
    return {"funds": len(synced), "created": created, "rebuilt": len(changes), "prices": updated, "mismatches": mismatches}
