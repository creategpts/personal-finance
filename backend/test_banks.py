"""Runnable check for the Enable Banking inbox (no network). Run from backend/: `python test_banks.py`."""

from datetime import date, datetime

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import enablebanking as eb
from app import models

TODAY = date(2026, 12, 8)


def session():
    engine = create_engine("sqlite://")
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    for name, kind in [("CG Rural", "gasto"), ("Bankinter", "ahorro"), ("Restaurantes", "expense"), ("Nómina", "income")]:
        db.add(models.Category(name=name, type=kind))
    db.add(models.BankLink(account="CG Rural", aspsp="Caja Rural de Navarra", session_id="s1", account_uid="u1", created_at=datetime(2026, 12, 1)))
    db.commit()
    return db


def tx(ref, amount, text, day="2026-12-05", indicator="DBIT", status="BOOK"):
    return {
        "entry_reference": ref,
        "transaction_amount": {"amount": str(amount), "currency": "EUR"},
        "credit_debit_indicator": indicator,
        "booking_date": day,
        "remittance_information": [text],
        "status": status,
    }


class FakeClient:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def transactions(self, uid, date_from):
        self.calls.append((uid, date_from))
        return self.pages


class Resp:
    def __init__(self, body):
        self.ok, self.status_code, self._body = True, 200, body

    def json(self):
        return self._body


class FakeHttp:
    def __init__(self, pages):
        self.pages, self.requests = list(pages), []

    def request(self, method, url, headers, timeout, **kwargs):
        self.requests.append((method, url, headers, kwargs))
        return Resp(self.pages.pop(0))


def test_client_signs_rs256_and_follows_pages():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    http = FakeHttp([{"transactions": [tx("a", 1, "x")], "continuation_key": "k"}, {"transactions": [tx("b", 2, "y")], "continuation_key": None}])
    got = eb.EnableBankingClient("app-1", pem, http).transactions("u1", date(2026, 11, 24))
    assert [t["entry_reference"] for t in got] == ["a", "b"]
    assert http.requests[1][3]["params"] == {"date_from": "2026-11-24", "continuation_key": "k"}
    token = http.requests[0][2]["Authorization"].removeprefix("Bearer ")
    assert jwt.get_unverified_header(token) == {"alg": "RS256", "kid": "app-1", "typ": "JWT"}
    claims = jwt.decode(token, key.public_key(), algorithms=["RS256"], audience="api.enablebanking.com")
    assert claims["iss"] == "enablebanking.com" and claims["exp"] - claims["iat"] == 3600


def test_sync_twice_keeps_one_pending_row_and_skips_unbooked():
    db = session()
    client = FakeClient([tx("r1", 16, "TJ-CAFE BAR GOIZARGI 1234"), tx("r2", 5, "pendiente", status="PDNG")])
    first = eb.sync(db, client, TODAY)
    second = eb.sync(db, client, TODAY)
    assert first == {"fetched": 1, "pending": 1, "errors": [], "auto": []}, first
    assert second == {"fetched": 0, "pending": 1, "errors": [], "auto": []}, second
    assert client.calls == [("u1", date(2026, 11, 24)), ("u1", date(2026, 12, 1))]
    row = db.query(models.BankTransaction).one()
    assert (row.amount, row.ref) == (-16, "CG Rural:r1")


def test_expired_consent_is_reported_not_fetched():
    db = session()
    db.query(models.BankLink).one().valid_until = datetime(2026, 1, 1)
    client = FakeClient([tx("r1", 16, "x")])
    out = eb.sync(db, client, TODAY)
    assert client.calls == [] and "caducó" in out["errors"][0]


def test_review_learns_counterpart_and_matches_existing():
    db = session()
    eb.store(db, "CG Rural", [tx("r1", 16, "TJ-CAFE BAR GOIZARGI 1234", day="2026-12-01")])
    db.commit()
    [row] = eb.pending(db)
    assert (row["origin"], row["destination"], row["amount"], row["match_id"]) == ("CG Rural", "", 16, None)
    assert eb.decide(db, [{"id": row["id"], "action": "create", "concept": "Café", "origin": "CG Rural", "destination": "Restaurantes"}]) == 1
    mov = db.query(models.Movement).one()
    assert (mov.concept, mov.status, mov.week) == ("Café", models.MovementStatus.done, 49)

    planned = models.Movement(concept="Nómina dic", amount=2000, status=models.MovementStatus.plan, date=date(2026, 12, 2), year=2026, month=12, week=49, origin="Nómina", destination="CG Rural")
    db.add(planned)
    db.commit()
    eb.store(db, "CG Rural", [
        tx("r2", 16, "TJ-CAFE BAR GOIZARGI 9876", day="2026-12-06"),
        tx("r3", 2000, "NOMINA ACME", day="2026-12-04", indicator="CRDT"),
        tx("r4", 9.5, "algo nuevo", day="2026-12-06"),
    ])
    db.commit()
    rows = {r["text"]: r for r in eb.pending(db)}
    cafe, nomina, nuevo = rows["TJ-CAFE BAR GOIZARGI 9876"], rows["NOMINA ACME"], rows["algo nuevo"]
    assert (cafe["destination"], cafe["concept"]) == ("Restaurantes", "Café"), cafe
    assert (nomina["origin"], nomina["destination"], nomina["match_id"]) == ("Nómina", "CG Rural", planned.id), nomina
    assert nuevo["destination"] == "Restaurantes"  # most used counterpart as a starting point

    eb.decide(db, [
        {"id": nomina["id"], "action": "link", "movement_id": planned.id},
        {"id": nuevo["id"], "action": "ignore"},
    ])
    assert planned.status == models.MovementStatus.done
    assert [r["text"] for r in eb.pending(db)] == ["TJ-CAFE BAR GOIZARGI 9876"]
    assert db.query(models.Movement).count() == 2


def test_create_rejects_unknown_category_and_writes_nothing():
    db = session()
    eb.store(db, "CG Rural", [tx("r1", 16, "x")])
    db.commit()
    [row] = eb.pending(db)
    try:
        eb.decide(db, [{"id": row["id"], "action": "create", "concept": "", "origin": "CG Rural", "destination": "Inventada"}])
        raise AssertionError("expected ValueError")
    except ValueError as e:
        assert "Inventada" in str(e)
    db.rollback()
    assert db.query(models.Movement).count() == 0 and eb.pending(db)


def mov(db, concept, amount, origin, destination, day, status=models.MovementStatus.done):
    m = models.Movement(concept=concept, amount=amount, status=status, date=date.fromisoformat(day), year=2026, month=12, week=49, origin=origin, destination=destination)
    db.add(m)
    db.commit()
    return m


def kinds(auto):
    return sorted((a["kind"], a["text"]) for a in auto)


def test_auto_pairs_transfer_between_linked_accounts():
    db = session()
    eb.store(db, "CG Rural", [tx("o1", 500, "trf. asier martinez", day="2026-12-03")])
    eb.store(db, "Bankinter", [tx("i1", 500, "TRANSF DE ASIER", day="2026-12-04", indicator="CRDT")])
    db.commit()
    auto = eb.auto_resolve(db)
    assert kinds(auto) == [("transfer", "trf. asier martinez")], auto
    m = db.query(models.Movement).one()
    assert (m.origin, m.destination, m.amount, m.date, m.concept) == ("CG Rural", "Bankinter", 500, date(2026, 12, 3), "Traspaso")
    assert {t.movement_id for t in db.query(models.BankTransaction)} == {m.id}


def test_two_equal_transfers_stay_for_review():
    db = session()
    eb.store(db, "CG Rural", [tx("o1", 500, "trf a", day="2026-12-03"), tx("o2", 500, "trf b", day="2026-12-03")])
    eb.store(db, "Bankinter", [tx("i1", 500, "entra", day="2026-12-03", indicator="CRDT")])
    db.commit()
    assert eb.auto_resolve(db) == []
    assert db.query(models.Movement).count() == 0 and len(eb.pending(db)) == 3


def test_auto_links_the_single_existing_movement_and_the_late_transfer_leg():
    db = session()
    planned = mov(db, "Nómina dic", 2000, "Nómina", "CG Rural", "2026-12-02", models.MovementStatus.plan)
    first_leg = mov(db, "Ahorro", 300, "CG Rural", "Bankinter", "2026-12-05")
    eb.store(db, "CG Rural", [tx("n", 2000, "NOMINA ACME", day="2026-12-04", indicator="CRDT"), tx("o", 300, "trf", day="2026-12-05")])
    db.commit()
    eb.auto_resolve(db)
    eb.store(db, "Bankinter", [tx("i", 300, "entra", day="2026-12-06", indicator="CRDT")])
    db.commit()
    auto = eb.auto_resolve(db)
    assert kinds(auto) == [("linked", "entra")], auto
    assert planned.status == models.MovementStatus.done
    assert {t.ref: t.movement_id for t in db.query(models.BankTransaction)} == {"CG Rural:n": planned.id, "CG Rural:o": first_leg.id, "Bankinter:i": first_leg.id}
    assert db.query(models.Movement).count() == 2


def test_two_possible_existing_movements_stay_for_review():
    db = session()
    mov(db, "Café", 16, "CG Rural", "Restaurantes", "2026-12-04")
    mov(db, "Cena", 16, "CG Rural", "Restaurantes", "2026-12-06")
    eb.store(db, "CG Rural", [tx("r1", 16, "TJ-BAR", day="2026-12-05")])
    db.commit()
    assert eb.auto_resolve(db) == []
    assert eb.pending(db)[0]["match_id"] is not None


def test_known_merchant_imports_itself_but_mixed_text_only_suggests():
    db = session()
    eb.store(db, "CG Rural", [tx("a", 16, "TJ-CAFE BAR GOIZARGI 1234", day="2026-11-01"), tx("t1", 50, "trf.asier martinez", day="2026-11-02"), tx("t2", 70, "trf.asier martinez", day="2026-11-03")])
    db.commit()
    ids = {r["text"] + str(r["amount"]): r["id"] for r in eb.pending(db)}
    eb.decide(db, [
        {"id": ids["TJ-CAFE BAR GOIZARGI 123416.0"], "action": "create", "concept": "Café", "origin": "CG Rural", "destination": "Restaurantes"},
        {"id": ids["trf.asier martinez50.0"], "action": "create", "concept": "a Bankinter", "origin": "CG Rural", "destination": "Bankinter"},
        {"id": ids["trf.asier martinez70.0"], "action": "create", "concept": "cena", "origin": "CG Rural", "destination": "Restaurantes"},
    ])
    eb.store(db, "CG Rural", [tx("b", 12.5, "TJ-CAFE BAR GOIZARGI 9999", day="2026-12-06"), tx("t3", 40, "trf.asier martinez", day="2026-12-06")])
    db.commit()
    auto = eb.auto_resolve(db)
    assert kinds(auto) == [("rule", "TJ-CAFE BAR GOIZARGI 9999")], auto
    cafe = db.query(models.Movement).filter_by(amount=12.5).one()
    assert (cafe.concept, cafe.origin, cafe.destination) == ("Café", "CG Rural", "Restaurantes")
    [left] = eb.pending(db)
    assert left["text"] == "trf.asier martinez" and left["destination"] == "Restaurantes"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
