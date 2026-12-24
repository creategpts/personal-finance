"""Runnable check for the MyInvestor sync (no network). Run from backend/: `python test_myinvestor.py`."""

from datetime import date, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import investment_logic, models, myinvestor_sync as sync
from app.myinvestor_client import MyInvestorClient, MyInvestorError

TODAY = date(2026, 12, 8)


class Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.ok = status, body or {}, 200 <= status < 300

    def json(self):
        return self._body


def data(d):
    return {"payload": {"data": d}}


class FakeHttp:
    """Scripted MyInvestor: answers by path, records every URL hit."""

    def __init__(self, posts):
        self.posts, self.urls, self.headers = posts, [], []

    def post(self, url, json=None, headers=None, timeout=None):
        self.urls.append(url)
        self.headers.append(headers)
        path = url.split("api.myinvestor.es", 1)[1]
        for prefix, answers in self.posts.items():
            if path.startswith(prefix):
                return answers.pop(0)(json) if callable(answers[0]) else answers.pop(0)
        raise AssertionError(f"unexpected POST {path}")


def test_login_sms_flow():
    sig_req, sig_id = "11111111-1111-1111-1111-111111111111", "sig-9"
    http = FakeHttp(
        {
            "/login/api/v2/auth/token": [
                Resp(202, data({"signatureRequestId": sig_req, "pendingSignatureMethods": [["OTP_SMS"]]})),
                Resp(201, data({"accessToken": "tok", "refreshToken": "r", "refreshExpiresIn": 1800})),
            ],
            f"/signature/api/v3/public/signature/{sig_req}?method=OTP_SMS": [Resp(200, data({"signatureId": sig_id}))],
            f"/signature/api/v3/public/signature/{sig_req}/validate/{sig_id}": [Resp(200, data({"status": "COMPLETE"}))],
        }
    )
    step1 = MyInvestorClient(device_id="dev", session=http).login("12345678Z", "pw")
    assert step1.status == "code" and step1.process_id == f"{sig_req}|{sig_id}"

    client = MyInvestorClient(device_id="dev", session=http)
    assert client.login("12345678Z", "pw", step1.process_id, "12345").status == "invalid_code"  # 5 digits
    assert client.login("12345678Z", "pw", step1.process_id, "123456").status == "ok"
    assert client.token == "tok"
    assert all(u.startswith("https://api.myinvestor.es/") for u in http.urls)
    assert all(h["x-device-id"] == "dev" for h in http.headers)


def test_login_otp_and_errors():
    http = FakeHttp(
        {
            "/login/api/v2/auth/token": [
                Resp(202, data({"otpId": "otp-1", "signatureRequestId": "sr-1"})),
                lambda body: Resp(200, data({"accessToken": "t2"})) if body["code"] == "654321" and body["otpId"] == "otp-1" else Resp(400),
                Resp(400),
                Resp(403, {"status": {"code": "SECURITY_001", "message": "captcha"}}),
            ]
        }
    )
    c = MyInvestorClient(session=http)
    r = c.login("u", "p")
    assert (r.status, r.process_id) == ("code", "otp-1|sr-1")
    assert c.login("u", "p", r.process_id, "654321").status == "ok"
    assert c.login("u", "bad").status == "invalid_credentials"
    assert c.login("u", "p").status == "captcha"


class FakeClient:
    def __init__(self):
        self.order_ranges = []

    def security_accounts(self):
        return [{"accountId": "sec-1"}]

    def security_account_details(self, sec_id):
        return {
            "securitiesAccountInvestments": {
                "INDEXED_FUND": {
                    "investmentList": [
                        {"isin": "ie00b03hd191", "investmentName": "Vanguard Global", "shares": "1.5", "originCurrencyLiquidationValue": "40.5", "liquidationValueCurrency": "EUR", "initialInvestment": "70.25"},
                        {"isin": "FR0000447823", "investmentName": " AXA Trésor ", "shares": "3", "originCurrencyLiquidationValue": "2698.12", "liquidationValueCurrency": "EUR", "initialInvestment": "8000"},
                    ]
                },
                "BROKER": {"investmentList": [{"isin": "STOCK"}]},
            }
        }

    def fund_orders(self, sec_id, from_date, to_date):
        self.order_ranges.append((from_date, to_date))
        return [
            {"reference": "o1", "status": "COMPLETE", "operationType": "INVESTMENT_FUNDS_SUBSCRIPTION", "isin": "IE00B03HD191", "orderDate": "2026-12-01"},
            {"reference": "o2", "status": "COMPLETE", "operationType": "INVESTMENT_FUND_REIMBURSEMENT", "isin": "IE00B03HD191", "orderDate": "2026-12-03"},
            {"reference": "o3", "status": "PENDING", "operationType": "INVESTMENT_FUNDS_SUBSCRIPTION", "isin": "IE00B03HD191", "orderDate": "2026-12-05"},
            {"reference": "o4", "status": "COMPLETE", "operationType": "INVESTMENT_FUNDS_SUBSCRIPTION", "isin": "FR0000447823", "orderDate": "2026-12-04"},
            {"reference": "o5", "status": "COMPLETE", "operationType": "SOMETHING_ELSE", "isin": "IE00B03HD191", "orderDate": "2026-12-04"},
        ]

    def fund_order_details(self, sec_id, ref):
        return {
            "o1": {"orderDate": "2026-12-01", "executionDate": "2026-12-02T00:00:00Z", "executedShares": "3", "grossAmountOperationFundCurrency": "120"},
            "o2": {
                "orderDate": "2026-12-03",
                "relatedOperations": [
                    {"executionDate": "2026-12-05T00:00:00Z", "executedShares": "1", "grossAmountOperationFundCurrency": "41"},
                    {"executedShares": "0.5", "grossAmountOperationFundCurrency": "20.5"},
                ],
            },
            "o4": {"orderDate": "2026-12-04", "executedShares": "3", "grossAmountOperationFundCurrency": "8000"},
        }[ref]


def make_db():
    engine = create_engine("sqlite://")
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(models.Category(name="Fondos", type="inversion"))
    vanguard = models.Investment(name="Vanguard (app)", type="fondo_inversion", isin="IE00B03HD191", account="Fondos")
    vanguard.transactions.append(models.InvestmentTransaction(date=date(2026, 11, 1), units=9.0, amount=300.0, kind="flow", note="manual"))
    other = models.Investment(name="Cripto", type="criptomoneda", isin="BTC", account="Fondos", current_price=5.0)
    other.transactions.append(models.InvestmentTransaction(date=date(2026, 1, 1), units=1.0, amount=50.0, kind="flow"))
    db.add_all([vanguard, other])
    db.commit()
    return db


def test_fetch_full_history_completed_only():
    c = FakeClient()
    positions, orders = sync.fetch(c, TODAY)
    assert [p["isin"] for p in positions] == ["ie00b03hd191", "FR0000447823"]  # funds only, no BROKER
    assert [o["reference"] for o in orders] == ["o1", "o2", "o4"]
    assert c.order_ranges == [(sync.HISTORY_START, TODAY)]
    assert sync.executed(orders[0]) == (date(2026, 12, 2), 3.0, 120.0)
    assert sync.executed(orders[1]) == (date(2026, 12, 5), -1.5, -61.5)  # partial executions summed


def test_apply_makes_app_match_myinvestor():
    db = make_db()
    positions, orders = sync.fetch(FakeClient(), TODAY)
    backups = []
    out = sync.apply(db, positions, orders, TODAY, lambda: backups.append(1))

    assert backups == [1]  # manual Vanguard rows were about to be replaced
    assert out["created"] == ["AXA Trésor"] and out["rebuilt"] == 2 and out["prices"] == 2 and out["funds"] == 2
    assert out["mismatches"] == []

    vanguard = db.query(models.Investment).filter_by(isin="IE00B03HD191").one()
    assert [(t.date, t.units, t.amount, t.note) for t in vanguard.transactions] == [
        (date(2026, 12, 2), 3.0, 120.0, "MyInvestor"),
        (date(2026, 12, 5), -1.5, -61.5, "MyInvestor"),
    ]
    assert vanguard.current_price == 40.5 and [(s.date, s.price) for s in vanguard.snapshots] == [(TODAY, 40.5)]
    assert vanguard.cost_basis == 70.25
    assert investment_logic.holding_stats_for(vanguard)["total_invertido"] == 70.25  # MyInvestor's cost, not the replay (58.5)

    axa = db.query(models.Investment).filter_by(isin="FR0000447823").one()
    assert (axa.type, axa.account, axa.target_weight, axa.current_price) == ("fondo_inversion", "Fondos", 0, 2698.12)

    crypto = db.query(models.Investment).filter_by(isin="BTC").one()
    assert [(t.units, t.amount, t.note) for t in crypto.transactions] == [(1.0, 50.0, None)]  # untouched

    again = sync.apply(db, positions, orders, TODAY, lambda: backups.append(2))
    assert backups == [1] and again["rebuilt"] == 0 and again["created"] == []  # repeat sync changes nothing


def test_failed_backup_writes_nothing():
    db = make_db()
    positions, orders = sync.fetch(FakeClient(), TODAY)

    def boom():
        raise OSError("disk full")

    try:
        sync.apply(db, positions, orders, TODAY, boom)
        raise AssertionError("applied without backup")
    except OSError:
        db.rollback()
    vanguard = db.query(models.Investment).filter_by(isin="IE00B03HD191").one()
    assert [(t.units, t.note) for t in vanguard.transactions] == [(9.0, "manual")]
    assert db.query(models.Investment).filter_by(isin="FR0000447823").count() == 0


def test_no_backup_when_nothing_manual_is_replaced():
    db = make_db()
    db.query(models.InvestmentTransaction).filter_by(note="manual").delete()
    db.commit()
    positions, orders = sync.fetch(FakeClient(), TODAY)
    sync.apply(db, positions, orders, TODAY, lambda: (_ for _ in ()).throw(AssertionError("unneeded backup")))


def test_mismatch_reported():
    db = make_db()
    positions, orders = sync.fetch(FakeClient(), TODAY)
    positions[0] = {**positions[0], "shares": "2"}
    out = sync.apply(db, positions, orders, TODAY, lambda: None)
    assert out["mismatches"] == ["Vanguard (app): app 1.5000 / MyInvestor 2.0000"]


def test_stored_credentials():
    import os
    import tempfile
    from pathlib import Path

    from app.routers.myinvestor import ENV_FILE, stored_credentials

    assert ENV_FILE.name == ".env.myinvestor" and ENV_FILE.parent.name == "backend"
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("MYINVESTOR_")}
    try:
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / ".env.myinvestor"
            assert stored_credentials(f) is None
            f.write_text("# c\nMYINVESTOR_USER=12345678Z\nMYINVESTOR_PASSWORD='p=w'\n")
            assert stored_credentials(f) == ("12345678Z", "p=w")
            f.write_text("MYINVESTOR_USER=12345678Z\nMYINVESTOR_PASSWORD=\n")
            assert stored_credentials(f) is None
            os.environ["MYINVESTOR_PASSWORD"] = "env-wins"
            assert stored_credentials(f) == ("12345678Z", "env-wins")
    finally:
        os.environ.pop("MYINVESTOR_PASSWORD", None)
        os.environ.update(saved)


def test_router_requires_credentials_and_never_echoes_them():
    from fastapi import HTTPException

    from app import schemas
    from app.routers import myinvestor as r

    import tempfile
    from pathlib import Path

    db = make_db()
    original, real_session = r.stored_credentials, r.SESSION_FILE
    r.SESSION_FILE = Path(tempfile.mkdtemp()) / "session"
    try:
        r.stored_credentials = lambda: None
        try:
            r.sync(schemas.MyInvestorSyncRequest(), db)
            raise AssertionError("synced without credentials")
        except HTTPException as e:
            assert e.status_code == 422
        assert db.get(models.Setting, "myinvestor_device_id") is None

        class Bad(MyInvestorClient):
            def login(self, *a):
                from app.myinvestor_client import LoginResult

                return LoginResult("invalid_credentials")

        r.stored_credentials = lambda: ("12345678Z", "secret")
        r.MyInvestorClient, real = Bad, r.MyInvestorClient
        try:
            res = r.sync(schemas.MyInvestorSyncRequest(), db).model_dump_json()
        finally:
            r.MyInvestorClient = real
        assert '"invalid_credentials"' in res and "secret" not in res and "12345678Z" not in res
    finally:
        r.stored_credentials, r.SESSION_FILE = original, real_session


def test_saved_session_skips_login_and_is_renewed_when_rejected():
    import os
    import tempfile
    from pathlib import Path

    from app import schemas
    from app.myinvestor_client import LoginResult
    from app.routers import myinvestor as r

    logins, seen = [], []

    class Session(FakeClient):
        def __init__(self, device_id=None):
            super().__init__()
            self.device_id = device_id or "dev"
            self.token = None

        def login(self, *a):
            logins.append(1)
            self.token = "fresh"
            return LoginResult("ok")

        def security_accounts(self):
            seen.append(self.token)
            if self.token == "expired":
                raise MyInvestorError("GET x -> 401", 401)
            return super().security_accounts()

    session_file = Path(tempfile.mkdtemp()) / "session"
    originals = r.stored_credentials, r.MyInvestorClient, r.SESSION_FILE
    r.stored_credentials, r.MyInvestorClient, r.SESSION_FILE = (lambda: ("u", "p")), Session, session_file
    try:
        db = make_db()
        assert r.sync(schemas.MyInvestorSyncRequest(), db).status == "ok"
        assert logins == [1] and session_file.read_text() == "fresh"
        assert os.stat(session_file).st_mode & 0o777 == 0o600

        assert r.sync(schemas.MyInvestorSyncRequest(), db).status == "ok"
        assert logins == [1]  # reused, no new login

        session_file.write_text("expired")
        assert r.sync(schemas.MyInvestorSyncRequest(), db).status == "ok"
        assert logins == [1, 1] and session_file.read_text() == "fresh" and "expired" in seen
    finally:
        r.stored_credentials, r.MyInvestorClient, r.SESSION_FILE = originals


def test_concurrent_sync_is_rejected():
    from fastapi import HTTPException

    from app import schemas
    from app.routers import myinvestor as r

    r._SYNC_LOCK.acquire()
    try:
        r.sync(schemas.MyInvestorSyncRequest(), make_db())
        raise AssertionError("second sync ran concurrently")
    except HTTPException as e:
        assert e.status_code == 409
    finally:
        r._SYNC_LOCK.release()


def test_synced_funds_are_read_only_crypto_stays_manual():
    from fastapi import HTTPException

    from app import ft_price, schemas
    from app.routers import investments as r

    db = make_db()
    fund = db.query(models.Investment).filter_by(isin="IE00B03HD191").one()
    crypto = models.Investment(name="BTC", type="criptomoneda", account="Kraken", current_price=1.0)
    db.add(crypto)
    db.commit()
    tx = schemas.InvestmentTransactionCreate(date=TODAY, units=1, amount=10)

    for call in (
        lambda: r.add_transaction(fund.id, tx, db),
        lambda: r.update_transaction(fund.id, fund.transactions[0].id, tx, db),
        lambda: r.delete_transaction(fund.id, fund.transactions[0].id, db),
    ):
        try:
            call()
            raise AssertionError("manual write on a synced fund")
        except HTTPException as e:
            assert e.status_code == 409
    assert r._serialize(fund).synced is True and r._serialize(crypto).synced is False

    out = r.add_transaction(crypto.id, tx, db)
    assert len(out.transactions) == 1

    edit = dict(name="Vanguard", type="fondo_inversion", isin="IE00B03HD191", account="CV", current_price=999.0)
    r.update_investment(fund.id, schemas.InvestmentUpdate(**edit), db)
    assert fund.current_price != 999.0 and fund.account == "CV"  # metadata editable, price is not
    r.update_investment(crypto.id, schemas.InvestmentUpdate(**{**edit, "name": "BTC", "type": "criptomoneda", "isin": None, "current_price": 5.0}), db)
    assert crypto.current_price == 5.0

    fund.current_price, fund.ft_symbol = 40.5, "IE00B03HD191:EUR"
    db.commit()
    original = ft_price.fetch_ft_history_eur
    ft_price.fetch_ft_history_eur = lambda symbol, start, end: [(TODAY - timedelta(days=2), 39.0)]
    try:
        assert r.sync_market(fund.id, db=db).ok
    finally:
        ft_price.fetch_ft_history_eur = original
    assert fund.current_price == 40.5 and [h.price for h in fund.price_history] == [39.0]  # history only


def test_delete_investment_removes_children():
    from app.routers import investments as r

    db = make_db()
    fund = db.query(models.Investment).filter_by(isin="IE00B03HD191").one()
    fund.price_history = [models.PriceHistory(date=TODAY - timedelta(days=i), price=1.0) for i in range(50)]
    fund.snapshots.append(models.PriceSnapshot(date=TODAY, price=1.0))
    db.commit()
    r.delete_investment(fund.id, db)
    assert db.query(models.Investment).filter_by(isin="IE00B03HD191").count() == 0
    assert db.query(models.PriceHistory).count() == db.query(models.PriceSnapshot).count() == 0
    assert db.query(models.InvestmentTransaction).filter_by(note="manual").count() == 0


def test_each_account_only_counts_its_own_investments():
    from app.routers.account_values import latest

    db = make_db()
    db.add(models.Category(name="Kraken", type="inversion"))
    fund = db.query(models.Investment).filter_by(isin="IE00B03HD191").one()
    fund.current_price = 40.0  # 9 units, cost 300 -> value 360, +60
    crypto = db.query(models.Investment).filter_by(name="Cripto").one()
    crypto.account, crypto.current_price = "Kraken", 500.0  # 1 unit, cost 50 -> value 500, +450
    db.commit()

    values = {i.category: i.amount for i in latest(db).items}
    assert values["Fondos"] == 360.0 and values["Kraken"] == 500.0


def test_unsettled_sale_is_not_a_mismatch():
    db = make_db()
    positions, orders = sync.fetch(FakeClient(), TODAY)
    positions[0] = {**positions[0], "shares": "3", "initialInvestment": "120"}
    out = sync.apply(db, positions, orders, TODAY, lambda: None)
    vanguard = db.query(models.Investment).filter_by(isin="IE00B03HD191").one()
    assert out["mismatches"] == []
    assert [(t.units, t.amount) for t in vanguard.transactions] == [(3.0, 120.0)]  # sale waits until MyInvestor shows it
    assert vanguard.cost_basis == 120

    positions[0] = {**positions[0], "shares": "1.5", "initialInvestment": "58.5"}
    sync.apply(db, positions, orders, TODAY, lambda: None)
    assert [(t.units, t.amount) for t in vanguard.transactions] == [(3.0, 120.0), (-1.5, -61.5)]
    assert vanguard.cost_basis == 58.5


def test_cash_orders_become_movements_once():
    db = make_db()
    db.add(models.Category(name="CAR", type="ahorro"))
    db.add(sync._movement("Inversión a mano", date(2026, 12, 2), 120.0, "CAR", "Fondos"))
    db.commit()
    positions, orders = sync.fetch(FakeClient(), TODAY)
    out = sync.apply(db, positions, orders, TODAY, lambda: None)
    rows = [(m.date, m.amount, m.origin, m.destination, m.concept) for m in db.query(models.Movement).order_by(models.Movement.date)]
    assert out["cash_movements"] == 2
    assert rows == [
        (date(2026, 12, 2), 120.0, "CAR", "Fondos", "Inversión a mano"),
        (date(2026, 12, 3), 61.5, "Fondos", "CAR", "Reembolso 03/12/2026"),
        (date(2026, 12, 4), 8000.0, "CAR", "Fondos", "Inversión 04/12/2026"),
    ]
    assert sync.apply(db, positions, orders, TODAY, lambda: None)["cash_movements"] == 0


def test_orders_completed_later_only_add_the_rest_of_the_day():
    db = make_db()
    db.add(models.Category(name="CAR", type="ahorro"))
    db.add(sync._movement("Inversión a mano", date(2026, 11, 1), 300.0, "CAR", "Fondos"))
    db.commit()
    positions, orders = sync.fetch(FakeClient(), TODAY)
    late = {**orders[0], "reference": "o6", "isin": "FR0000447823"}
    sync.apply(db, positions, [orders[0]], TODAY, lambda: None)
    sync.apply(db, positions, [orders[0], late], TODAY, lambda: None)
    rows = [(m.date, m.amount) for m in db.query(models.Movement).filter_by(destination="Fondos").order_by(models.Movement.id)]
    assert rows == [(date(2026, 11, 1), 300.0), (date(2026, 12, 1), 120.0), (date(2026, 12, 1), 120.0)]


if __name__ == "__main__":
    test_login_sms_flow()
    test_login_otp_and_errors()
    test_fetch_full_history_completed_only()
    test_apply_makes_app_match_myinvestor()
    test_failed_backup_writes_nothing()
    test_no_backup_when_nothing_manual_is_replaced()
    test_mismatch_reported()
    test_unsettled_sale_is_not_a_mismatch()
    test_cash_orders_become_movements_once()
    test_orders_completed_later_only_add_the_rest_of_the_day()
    test_stored_credentials()
    test_router_requires_credentials_and_never_echoes_them()
    test_saved_session_skips_login_and_is_renewed_when_rejected()
    test_concurrent_sync_is_rejected()
    test_synced_funds_are_read_only_crypto_stays_manual()
    test_delete_investment_removes_children()
    test_each_account_only_counts_its_own_investments()
    print("ok")
