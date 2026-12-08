"""Runnable check for the Kraken sync (no network). Run from backend/: `python test_kraken.py`."""

from datetime import date, datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import investment_logic, kraken_sync as sync, models

TODAY = date(2026, 12, 8)


def ts(d: date) -> float:
    return datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc).timestamp()


def leg(refid, type_, asset, amount, fee="0", when=date(2026, 11, 2), subtype=""):
    return {"refid": refid, "type": type_, "subtype": subtype, "asset": asset, "amount": amount, "fee": fee, "time": ts(when)}


LEDGER = [
    leg("T1", "trade", "ZEUR", "-500.0000", "1.3000"),
    leg("T1", "trade", "XXBT", "0.0100000000"),
    leg("S1", "spend", "ZEUR", "-100.0000", "1.5000", date(2026, 11, 20)),
    leg("S1", "receive", "XETH", "0.0400000000", when=date(2026, 11, 20)),
    leg("T2", "trade", "XXBT", "-0.0020000000", when=date(2026, 12, 1)),
    leg("T2", "trade", "ZEUR", "120.0000", "0.3000", date(2026, 12, 1)),
    leg("R1", "earn", "XBT.F", "0.0000500000", subtype="reward", when=date(2026, 12, 3)),
    leg("A1", "earn", "XBT.F", "0.0050000000", subtype="allocation", when=date(2026, 12, 3)),
    leg("A1", "earn", "XXBT", "-0.0050000000", subtype="allocation", when=date(2026, 12, 3)),
    leg("U1", "trade", "ZUSD", "-50.0000"),
    leg("U1", "trade", "SOL", "0.3000000000"),
    leg("D1", "deposit", "ZEUR", "1000.0000"),
]


def test_sign_matches_kraken_docs():
    secret = "kQH5HW/8p1uGOVjbgWA7FunAmGO8lsSUXNsu3eow76sz84Q18fWxnyRzBHCd3pd5nE9qa99HAZtuZuj6F1huXg=="
    postdata = "nonce=1616492376594&ordertype=limit&pair=XBTUSD&price=37500&type=buy&volume=1.25"
    expected = "4/dpxb3iT4tp/ZCVEwSnEsLxx0bqyhLpdfOpc6fn7OR8+UClSV5n9E6aSS8MPtnRfp32bAb0nmbRn6H8ndwLUQ=="
    assert sync.sign("/0/private/AddOrder", postdata, "1616492376594", secret) == expected


def test_asset_names():
    assert [sync.asset_name(a) for a in ("XXBT", "XBT.F", "XBT.M", "ZEUR", "XETH", "ETH2.S", "SOL", "DOT.S", "XXDG")] == [
        "BTC", "BTC", "BTC", "EUR", "ETH", "ETH", "SOL", "DOT", "DOGE",
    ]
    assert sync.kraken_code("BTC") == "XBT" and sync.kraken_code("ETH") == "ETH"


def test_flows_from_ledger():
    out, skipped = sync.flows(LEDGER)
    assert out["BTC"] == [
        (date(2026, 11, 2), 0.0, 1.3, "fee"),  # the trade's fee, tied to the asset, outside its cost
        (date(2026, 11, 2), 0.01, 500.0, "flow"),  # trade value, fee excluded (as Kraken's base de coste)
        (date(2026, 12, 1), -0.002, -120.0, "flow"),
        (date(2026, 12, 1), 0.0, 0.3, "fee"),
        (date(2026, 12, 3), 0.00005, 0.0, "flow"),  # reward: units at zero cost; allocation moves are ignored
    ], out["BTC"]
    assert out["ETH"] == [(date(2026, 11, 20), 0.0, 1.5, "fee"), (date(2026, 11, 20), 0.04, 100.0, "flow")]
    assert out["EUR"] == [  # every EUR entry, net per day: deposit 1000 - buy 501.3; -101.5; +119.7
        (date(2026, 11, 2), 498.7, 498.7, "flow"),
        (date(2026, 11, 20), -101.5, -101.5, "flow"),
        (date(2026, 12, 1), 119.7, 119.7, "flow"),
    ]
    assert "SOL" not in out and len(skipped) == 1 and "U1" in skipped[0]


def test_fee_charged_in_crypto():
    out, _ = sync.flows([
        leg("C1", "trade", "ZEUR", "-100.0000"),
        leg("C1", "trade", "XETH", "0.0500000000", "0.0005000000"),
        leg("W1", "withdrawal", "ZEUR", "-10.0000", "0.0900"),
    ])
    # 0.0005 ETH at 2000 EUR = 1 EUR of fee, out of the cost; the withdrawal fee goes to EUR
    assert out["ETH"] == [(date(2026, 11, 2), 0.0, 1.0, "fee"), (date(2026, 11, 2), 0.0495, 99.0, "flow")]
    assert out["EUR"] == [(date(2026, 11, 2), -110.09, -110.09, "flow"), (date(2026, 11, 2), 0.0, 0.09, "fee")]


def make_db():
    engine = create_engine("sqlite://")
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(models.Category(name="Kraken", type="inversion"))
    btc = models.Investment(name="BTC", type="criptomoneda", account="Kraken")
    btc.transactions.append(models.InvestmentTransaction(date=date(2026, 1, 1), units=1.0, amount=50.0, kind="flow", note="manual"))
    eth = models.Investment(name="ETH", type="criptomoneda", account="Kraken")
    fund = models.Investment(name="Fondo", type="fondo_inversion", isin="IE00B03HD191", account="Kraken")
    fund.transactions.append(models.InvestmentTransaction(date=date(2026, 1, 1), units=3.0, amount=30.0, kind="flow"))
    old_fees = models.Investment(name="Comisiones Kraken", type="criptomoneda", account="Kraken")
    old_fees.transactions.append(models.InvestmentTransaction(date=date(2026, 11, 2), units=1.3, amount=1.3, kind="flow", note="Kraken"))
    db.add_all([btc, eth, fund, old_fees])
    db.commit()
    return db


HELD = {"BTC": 0.00805, "ETH": 0.04, "ADA": 12.0, "EUR": 516.9}
PRICES = {"BTC": 80000.0, "ETH": 3000.0, "ADA": 0.5, "EUR": 1.0}


def test_apply_makes_app_match_kraken():
    db, backups = make_db(), []
    summary = sync.apply(db, HELD, LEDGER, PRICES, TODAY, lambda: backups.append(1))
    by = {i.name: i for i in db.query(models.Investment)}

    assert backups == [1]  # BTC had a manual transaction that got replaced
    assert summary["created"] == ["ADA", "EUR"] and by["ADA"].account == "Kraken"
    assert summary["funds"] == 4 and summary["rebuilt"] == 4 and summary["prices"] == 4
    assert "Comisiones Kraken" not in by  # the old standalone fee holding is gone
    assert [t.note for t in by["BTC"].transactions] == ["Kraken"] * 5  # 3 flows + 2 fees
    assert by["BTC"].current_price == 80000.0 and by["BTC"].snapshots[0].date == TODAY
    stats = investment_logic.holding_stats(by["BTC"].current_price, by["BTC"].transactions)
    assert abs(stats["units_held"] - 0.00805) < 1e-9
    assert by["Fondo"].transactions[0].units == 3.0  # funds untouched
    # ADA has a balance but no EUR purchase in the ledger (e.g. deposited from a wallet) -> reported
    assert any(m.startswith("ADA:") for m in summary["mismatches"]) and any("U1" in m for m in summary["mismatches"])
    assert not any(m.split(":")[0] in ("BTC", "ETH", "EUR") for m in summary["mismatches"])
    btc = investment_logic.holding_stats(by["BTC"].current_price, by["BTC"].transactions)
    assert abs(btc["total_invertido"] - 400.0) < 1e-9 and abs(btc["comisiones"] - 1.6) < 1e-9  # 0.008 BTC at 50000; 1.3 + 0.3
    assert abs(btc["plusvalia"] - (btc["valor_actual"] - 400.0 - 1.6)) < 1e-9
    eur = investment_logic.holding_stats(1.0, by["EUR"].transactions)
    assert abs(eur["units_held"] - 516.9) < 1e-9 and abs(eur["valor_actual"] - 516.9) < 1e-9
    kraken = [investment_logic.holding_stats(i.current_price, i.transactions) for i in by.values() if i.type == "criptomoneda"]
    invested = investment_logic.portfolio_summary(kraken)["total_invertido"]  # fees count as money put in
    realized = 120.0 - 0.2 * 500.0  # BTC sale: proceeds go to EUR, only its cost leaves BTC (average cost, as everywhere)
    assert abs(invested - (1000 + realized)) < 0.01, invested  # deposits + realized gains, no double count

    again = sync.apply(db, HELD, LEDGER, PRICES, TODAY, lambda: backups.append(2))
    assert again["rebuilt"] == 0 and again["created"] == [] and backups == [1]  # idempotent: nothing to rebuild, no backup


def test_failed_backup_writes_nothing():
    db = make_db()

    def boom():
        raise OSError("disk full")

    try:
        sync.apply(db, HELD, LEDGER, PRICES, TODAY, boom)
        raise AssertionError("apply went on without a backup")
    except OSError:
        db.rollback()
    btc = db.query(models.Investment).filter_by(name="BTC").one()
    assert [t.note for t in btc.transactions] == ["manual"] and db.query(models.Investment).count() == 4


class Resp:
    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


class FakeHttp:
    def __init__(self):
        self.posts, self.pages = [], 0

    def post(self, url, data=None, headers=None, timeout=None):
        self.posts.append((url, data, headers))
        if url.endswith("/Balance"):
            return Resp({"error": [], "result": {"XXBT": "0.0080500000", "XBT.F": "0.0000000001", "ZEUR": "900.00"}})
        if url.endswith("/Ledgers"):
            self.pages += 1
            if self.pages == 1:
                return Resp({"error": ["EAPI:Rate limit exceeded"]})
            ofs = int(dict(p.split("=") for p in data.split("&"))["ofs"])
            page = LEDGER[ofs : ofs + sync.LEDGER_PAGE]
            return Resp({"error": [], "result": {"ledger": {f"L{ofs + i}": e for i, e in enumerate(page)}, "count": len(LEDGER)}})
        raise AssertionError(url)

    def get(self, url, params=None, timeout=None):
        if params["pair"] == "XBTEUR":
            return Resp({"error": [], "result": {"XXBTZEUR": {"c": ["80000.1", "0.1"]}}})
        return Resp({"error": ["EQuery:Unknown asset pair"]})


def test_fetch_signs_paginates_and_retries():
    http, slept = FakeHttp(), []
    client = sync.KrakenClient("key", "a2V5", session=http, sleep=slept.append)
    held, ledger, prices = sync.fetch(client)

    assert set(held) == {"BTC", "EUR"} and abs(held["BTC"] - 0.00805) < 1e-9 and held["EUR"] == 900.0  # XBT.F folded into BTC
    assert len(ledger) == len(LEDGER) and slept == [5]
    assert prices == {"BTC": 80000.1, "EUR": 1.0}  # assets with no EUR market get no price; cash is 1
    nonces = [int(dict(p.split("=") for p in data.split("&"))["nonce"]) for _, data, _ in http.posts]
    assert nonces == sorted(set(nonces)) and all(h["API-Key"] == "key" and h["API-Sign"] for _, _, h in http.posts)


def test_router_requires_credentials_and_never_echoes_them():
    from fastapi import HTTPException

    from app.routers import kraken as r

    original = r.stored_credentials
    try:
        r.stored_credentials = lambda: None
        try:
            r.sync(make_db())
            raise AssertionError("synced without credentials")
        except HTTPException as e:
            assert e.status_code == 422 and ".env.kraken" in e.detail

        r.stored_credentials = lambda: ("the-key", "bm9wZQ==")
        original_fetch = r.fetch
        r.fetch = lambda client: (_ for _ in ()).throw(sync.KrakenError("EAPI:Invalid key"))
        try:
            res = r.sync(make_db())
        finally:
            r.fetch = original_fetch
        assert res.status == "error" and "Invalid key" in res.message and "the-key" not in res.message
    finally:
        r.stored_credentials = original


def test_stored_credentials():
    import os
    import tempfile
    from pathlib import Path

    from app.routers.kraken import stored_credentials

    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / ".env.kraken"
        assert stored_credentials(f) is None
        f.write_text("# comment\nKRAKEN_API_KEY=abc\nKRAKEN_API_SECRET='s3=cr3t'\n")
        assert stored_credentials(f) == ("abc", "s3=cr3t")
        os.environ["KRAKEN_API_KEY"] = "env-wins"
        try:
            assert stored_credentials(f) == ("env-wins", "s3=cr3t")
        finally:
            del os.environ["KRAKEN_API_KEY"]


if __name__ == "__main__":
    test_sign_matches_kraken_docs()
    test_asset_names()
    test_flows_from_ledger()
    test_fee_charged_in_crypto()
    test_apply_makes_app_match_kraken()
    test_failed_backup_writes_nothing()
    test_fetch_signs_paginates_and_retries()
    test_router_requires_credentials_and_never_echoes_them()
    test_stored_credentials()
    print("ok")
