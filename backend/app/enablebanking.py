"""Bank movements through Enable Banking (PSD2 open banking, read-only).

The bank's own consent screen is the only place credentials are typed; this app only
holds Enable Banking's application key (local file, never committed) and the session id
the bank grants. Pulled transactions land in BankTransaction as an inbox: nothing becomes
a Movement until the user reviews it, and a ref already seen is never pulled twice."""

import hashlib
import re
import time
from collections import Counter
from datetime import date, datetime, timedelta

import jwt
import requests
from sqlalchemy.orm import Session

from . import models

API = "https://api.enablebanking.com"
# late bookings: re-read this many days before the last sync, refs de-duplicate them
OVERLAP_DAYS = 7
MATCH_DAYS = 3
DEFAULT_CONSENT = timedelta(days=180)


class EnableBankingError(Exception):
    pass


class EnableBankingClient:
    def __init__(self, app_id: str, private_key: str, http: requests.Session | None = None):
        self.app_id = app_id
        self.private_key = private_key
        self.http = http or requests.Session()

    def _token(self) -> str:
        now = int(time.time())
        claims = {"iss": "enablebanking.com", "aud": "api.enablebanking.com", "iat": now, "exp": now + 3600}
        return jwt.encode(claims, self.private_key, algorithm="RS256", headers={"kid": self.app_id})

    def _call(self, method: str, path: str, **kwargs) -> dict:
        res = self.http.request(
            method, API + path, headers={"Authorization": f"Bearer {self._token()}"}, timeout=30, **kwargs
        )
        if not res.ok:
            try:
                detail = res.json().get("message") or res.json().get("error") or ""
            except ValueError:
                detail = ""
            raise EnableBankingError(f"Enable Banking {res.status_code} {detail}".strip())
        return res.json()

    def aspsps(self, country: str = "ES") -> list[dict]:
        return self._call("GET", "/aspsps", params={"country": country, "psu_type": "personal"})["aspsps"]

    def start_auth(self, aspsp: str, redirect_url: str, state: str, valid_until: datetime) -> str:
        body = {
            "access": {"valid_until": valid_until.strftime("%Y-%m-%dT%H:%M:%SZ")},
            "aspsp": {"name": aspsp, "country": "ES"},
            "state": state,
            "redirect_url": redirect_url,
            "psu_type": "personal",
        }
        return self._call("POST", "/auth", json=body)["url"]

    def create_session(self, code: str) -> dict:
        return self._call("POST", "/sessions", json={"code": code})

    def delete_session(self, session_id: str) -> None:
        self._call("DELETE", f"/sessions/{session_id}")

    def transactions(self, uid: str, date_from: date) -> list[dict]:
        out, key = [], None
        while True:
            params = {"date_from": date_from.isoformat()}
            if key:
                params["continuation_key"] = key
            page = self._call("GET", f"/accounts/{uid}/transactions", params=params)
            out += page.get("transactions") or []
            key = page.get("continuation_key")
            if not key:
                return out


def consent_until(aspsps: list[dict], name: str, now: datetime) -> datetime:
    seconds = next((a.get("maximum_consent_validity") for a in aspsps if a["name"] == name), None)
    return now + (timedelta(seconds=seconds) if seconds else DEFAULT_CONSENT) - timedelta(minutes=5)


def describe(tx: dict) -> str:
    parts = list(tx.get("remittance_information") or [])
    if not parts:
        side = tx.get("creditor") if tx.get("credit_debit_indicator") == "DBIT" else tx.get("debtor")
        parts = [(side or {}).get("name") or (tx.get("bank_transaction_code") or {}).get("description") or ""]
    return " ".join(p.strip() for p in parts if p).strip() or "Movimiento bancario"


def normalize(tx: dict, account: str) -> dict:
    amount = abs(float(tx["transaction_amount"]["amount"]))
    if tx.get("credit_debit_indicator") == "DBIT":
        amount = -amount
    day = date.fromisoformat(tx.get("booking_date") or tx.get("value_date") or tx["transaction_date"])
    text = describe(tx)
    ref = tx.get("entry_reference")
    if not ref:
        balance = (tx.get("balance_after_transaction") or {}).get("amount", "")
        ref = hashlib.sha256(f"{day}|{amount}|{text}|{balance}".encode()).hexdigest()[:32]
    return {"ref": f"{account}:{ref}", "account": account, "date": day, "amount": round(amount, 2), "text": text}


def store(db: Session, account: str, raw: list[dict]) -> int:
    """Insert booked transactions not seen before; returns how many were new."""
    seen = {r for (r,) in db.query(models.BankTransaction.ref).filter(models.BankTransaction.account == account)}
    new = 0
    for tx in raw:
        if tx.get("status", "BOOK") != "BOOK":
            continue
        row = normalize(tx, account)
        if row["ref"] in seen:
            continue
        seen.add(row["ref"])
        db.add(models.BankTransaction(**row, status="pending"))
        new += 1
    return new


def sync(db: Session, client: EnableBankingClient, today: date) -> dict:
    fetched, errors = 0, []
    for link in db.query(models.BankLink).filter(models.BankLink.session_id.isnot(None)).all():
        if link.valid_until and link.valid_until < datetime.utcnow():
            errors.append(f"{link.account}: el permiso del banco caducó, vuelve a conectarlo en Configuración")
            continue
        start = (link.last_synced or link.created_at.date()) - timedelta(days=OVERLAP_DAYS)
        try:
            fetched += store(db, link.account, client.transactions(link.account_uid, start))
        except (EnableBankingError, requests.RequestException, KeyError, ValueError) as e:
            errors.append(f"{link.account}: {e}")
            continue
        link.last_synced = today
        db.commit()
    auto = auto_resolve(db)
    pending = db.query(models.BankTransaction).filter(models.BankTransaction.status == "pending").count()
    return {"fetched": fetched, "pending": pending, "errors": errors, "auto": auto}


def text_key(text: str) -> str:
    return re.sub(r"[\W\d_]+", " ", text.lower()).strip()


def _learned(db: Session) -> dict[tuple[str, str, bool], tuple[str, str, bool]]:
    """(account, text key, is income) -> (counterpart, concept, always the same counterpart)
    from the latest review. A text sent to different places (your own name on transfers to
    several accounts) is not consistent, so it's only ever a suggestion."""
    rows = (
        db.query(models.BankTransaction, models.Movement)
        .join(models.Movement, models.Movement.id == models.BankTransaction.movement_id)
        .filter(models.BankTransaction.status == "imported")
        .order_by(models.BankTransaction.id)
        .all()
    )
    seen: dict[tuple[str, str, bool], set[str]] = {}
    learned = {}
    for tx, mov in rows:
        incoming = tx.amount > 0
        counterpart = mov.origin if incoming else mov.destination
        key = (tx.account, text_key(tx.text), incoming)
        seen.setdefault(key, set()).add(counterpart)
        learned[key] = (counterpart, mov.concept, len(seen[key]) == 1)
    return learned


def _fallback(db: Session, incoming: bool, account: str) -> str:
    """Most used counterpart for this account and direction, so a new merchant starts somewhere sensible."""
    col = models.Movement.origin if incoming else models.Movement.destination
    side = models.Movement.destination if incoming else models.Movement.origin
    counts = Counter(name for (name,) in db.query(col).filter(side == account))
    return counts.most_common(1)[0][0] if counts else ""


def _pending_txs(db: Session) -> list[models.BankTransaction]:
    return (
        db.query(models.BankTransaction)
        .filter(models.BankTransaction.status == "pending")
        .order_by(models.BankTransaction.date, models.BankTransaction.id)
        .all()
    )


def _linked_from(db: Session, account: str) -> set[int]:
    """Movements already backing a bank line of this account. Per account: both legs of a
    transfer between two linked banks rightly point at the same Movement."""
    rows = db.query(models.BankTransaction.movement_id).filter(
        models.BankTransaction.account == account, models.BankTransaction.movement_id.isnot(None)
    )
    return {m for (m,) in rows}


def _candidates(db: Session, tx: models.BankTransaction, taken: set[int]) -> list[models.Movement]:
    """Existing movements that may already record this bank line (typed by hand, a recurring
    plan, or the other leg of a transfer between two linked banks), closest date first."""
    side = models.Movement.destination if tx.amount > 0 else models.Movement.origin
    rows = (
        db.query(models.Movement)
        .filter(
            side == tx.account,
            models.Movement.date.between(tx.date - timedelta(days=MATCH_DAYS), tx.date + timedelta(days=MATCH_DAYS)),
        )
        .all()
    )
    hits = [m for m in rows if abs(m.amount - abs(tx.amount)) < 0.005 and m.id not in taken]
    return sorted(hits, key=lambda m: (abs((m.date - tx.date).days), m.id))


def _label(m: models.Movement) -> str:
    return f"{m.concept} · {m.origin} → {m.destination} · {m.date:%d/%m}"


def pending(db: Session) -> list[dict]:
    learned = _learned(db)
    claimed: set[int] = set()
    out = []
    for tx in _pending_txs(db):
        incoming = tx.amount > 0
        counterpart, concept, _ = learned.get((tx.account, text_key(tx.text), incoming), (None, tx.text, False))
        if counterpart is None:
            counterpart = _fallback(db, incoming, tx.account)
        match = next(iter(_candidates(db, tx, _linked_from(db, tx.account) | claimed)), None)
        if match:
            claimed.add(match.id)
        out.append(
            {
                "id": tx.id,
                "account": tx.account,
                "date": tx.date,
                "amount": abs(tx.amount),
                "text": tx.text,
                "concept": match.concept if match else concept,
                "origin": counterpart if incoming else tx.account,
                "destination": tx.account if incoming else counterpart,
                "match_id": match.id if match else None,
                "match_label": _label(match) if match else None,
            }
        )
    return out


def _movement(concept: str, day: date, amount: float, origin: str, destination: str) -> models.Movement:
    return models.Movement(
        concept=concept,
        amount=amount,
        status=models.MovementStatus.done,
        date=day,
        year=day.year,
        month=day.month,
        week=day.isocalendar()[1],
        origin=origin,
        destination=destination,
    )


def _same_transfer(a: models.BankTransaction, b: models.BankTransaction) -> bool:
    return a.account != b.account and abs(a.amount + b.amount) < 0.005 and abs((a.date - b.date).days) <= MATCH_DAYS


def _import(db: Session, tx: models.BankTransaction, mov: models.Movement) -> None:
    if mov.id is None:
        db.add(mov)
        db.flush()
    mov.status = models.MovementStatus.done
    tx.status, tx.movement_id = "imported", mov.id


def auto_resolve(db: Session) -> list[dict]:
    """Import, without asking, every pending line whose meaning is unambiguous:
    1. both legs of a transfer between two linked accounts (one candidate each way);
    2. a line that exactly one existing movement already records;
    3. a merchant reviewed before (same account, direction and text).
    Anything with two possible readings stays pending for the user."""
    names = {n for (n,) in db.query(models.Category.name)}
    done: list[dict] = []

    def report(kind: str, tx: models.BankTransaction, mov: models.Movement) -> None:
        done.append({"kind": kind, "account": tx.account, "date": tx.date, "amount": tx.amount, "text": tx.text, "movement": _label(mov)})

    txs = _pending_txs(db)
    for out in [t for t in txs if t.amount < 0]:
        if out.status != "pending":
            continue
        legs = [t for t in txs if t.amount > 0 and t.status == "pending" and _same_transfer(out, t)]
        if len(legs) != 1:
            continue
        rivals = [t for t in txs if t.amount < 0 and t.status == "pending" and _same_transfer(t, legs[0])]
        if rivals != [out]:
            continue
        mov = _movement("Traspaso", out.date, -out.amount, out.account, legs[0].account)
        _import(db, out, mov)
        _import(db, legs[0], mov)
        report("transfer", out, mov)

    for tx in [t for t in txs if t.status == "pending"]:
        hits = _candidates(db, tx, _linked_from(db, tx.account))
        if len(hits) == 1:
            _import(db, tx, hits[0])
            report("linked", tx, hits[0])

    learned = _learned(db)
    for tx in [t for t in txs if t.status == "pending"]:
        incoming = tx.amount > 0
        counterpart, concept, consistent = learned.get((tx.account, text_key(tx.text), incoming), ("", "", False))
        if not consistent or counterpart not in names or _candidates(db, tx, _linked_from(db, tx.account)):
            continue
        mov = _movement(concept, tx.date, abs(tx.amount), *((counterpart, tx.account) if incoming else (tx.account, counterpart)))
        _import(db, tx, mov)
        report("rule", tx, mov)

    db.commit()
    return done


def decide(db: Session, decisions: list[dict]) -> int:
    """Apply the review: create a Movement, link to an existing one, or ignore. Returns rows applied."""
    names = {n for (n,) in db.query(models.Category.name)}
    applied = 0
    for d in decisions:
        tx = db.get(models.BankTransaction, d["id"])
        if tx is None or tx.status != "pending":
            continue
        if d["action"] == "ignore":
            tx.status = "ignored"
        elif d["action"] == "link":
            mov = db.get(models.Movement, d.get("movement_id"))
            if mov is None:
                raise ValueError(f"El movimiento {d.get('movement_id')} no existe")
            _import(db, tx, mov)
        elif d["action"] == "create":
            origin, destination = d["origin"].strip(), d["destination"].strip()
            if not origin or not destination:
                raise ValueError(f"Falta origen o destino en «{tx.text}»")
            if unknown := {origin, destination} - names:
                raise ValueError(f"No existe la categoría {', '.join(sorted(unknown))}")
            _import(db, tx, _movement(d["concept"].strip() or tx.text, tx.date, abs(tx.amount), origin, destination))
        else:
            raise ValueError(f"Acción desconocida: {d['action']}")
        applied += 1
    db.commit()
    return applied
