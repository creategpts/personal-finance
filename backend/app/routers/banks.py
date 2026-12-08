"""Bank connections through Enable Banking (see enablebanking).

The application id and the path to its private key come from the environment
(ENABLEBANKING_*) or from backend/.env.enablebanking; the key file defaults to
backend/enablebanking.pem. Both are local only: git, Docker and Vercel ignore them."""

import secrets
import threading
from datetime import date, datetime
from pathlib import Path

import requests
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import enablebanking as eb
from .. import models, schemas
from ..database import get_db
from .myinvestor import ENV_FILE, read_env

router = APIRouter(prefix="/api/banks", tags=["banks"])

EB_ENV_FILE = ENV_FILE.parent / ".env.enablebanking"
DEFAULT_KEY_FILE = ENV_FILE.parent / "enablebanking.pem"
DEFAULT_REDIRECT = "http://localhost:5180/bancos/callback"
# ponytail: process-wide lock, enough for one uvicorn worker; a DB advisory lock if this ever runs multi-process
_SYNC_LOCK = threading.Lock()


def config(env_file: Path = EB_ENV_FILE) -> tuple[str, str, str] | None:
    """(app id, private key PEM, redirect url), or None when this machine isn't set up."""
    values = read_env(env_file, "ENABLEBANKING_")
    app_id = values.get("ENABLEBANKING_APP_ID")
    key_file = Path(values.get("ENABLEBANKING_KEY_FILE") or DEFAULT_KEY_FILE)
    if not app_id or not key_file.is_file():
        return None
    return app_id, key_file.read_text(), values.get("ENABLEBANKING_REDIRECT_URL") or DEFAULT_REDIRECT


def _client() -> tuple[eb.EnableBankingClient, str]:
    cfg = config()
    if cfg is None:
        raise HTTPException(
            status_code=422,
            detail="Falta ENABLEBANKING_APP_ID en backend/.env.enablebanking o la clave backend/enablebanking.pem (solo funciona en el equipo que los tiene)",
        )
    app_id, key, redirect = cfg
    return eb.EnableBankingClient(app_id, key), redirect


def _call(fn, *args):
    try:
        return fn(*args)
    except (eb.EnableBankingError, requests.RequestException) as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/aspsps", response_model=list[str])
def aspsps():
    client, _ = _client()
    return sorted(a["name"] for a in _call(client.aspsps))


@router.get("/links", response_model=list[schemas.BankLinkOut])
def list_links(db: Session = Depends(get_db)):
    return db.query(models.BankLink).filter(models.BankLink.session_id.isnot(None)).order_by(models.BankLink.account).all()


@router.post("/links/start")
def start_link(payload: schemas.BankLinkStart, db: Session = Depends(get_db)):
    if not db.query(models.Category).filter(models.Category.name == payload.account).first():
        raise HTTPException(status_code=404, detail=f"No existe la cuenta {payload.account}")
    client, redirect = _client()
    valid_until = eb.consent_until(_call(client.aspsps), payload.aspsp, datetime.utcnow())
    state = secrets.token_urlsafe(24)
    url = _call(client.start_auth, payload.aspsp, redirect, state, valid_until)
    link = db.query(models.BankLink).filter(models.BankLink.account == payload.account).first()
    if link is None:
        link = models.BankLink(account=payload.account, aspsp=payload.aspsp)
        db.add(link)
    link.aspsp, link.state = payload.aspsp, state
    db.commit()
    return {"url": url}


@router.post("/links/complete", response_model=schemas.BankLinkOut)
def complete_link(payload: schemas.BankLinkComplete, db: Session = Depends(get_db)):
    link = db.query(models.BankLink).filter(models.BankLink.state == payload.state).first()
    if link is None:
        raise HTTPException(status_code=404, detail="Esta autorización no corresponde a ninguna conexión en curso")
    client, _ = _client()
    session = _call(client.create_session, payload.code)
    accounts = session.get("accounts") or []
    if not accounts:
        raise HTTPException(status_code=422, detail="El banco no devolvió ninguna cuenta (¿la vinculaste al activar la app en Enable Banking?)")
    # ponytail: first account of the consent; pick by IBAN when a bank ever returns several
    account = accounts[0]
    if link.session_id and link.session_id != session["session_id"]:
        try:
            client.delete_session(link.session_id)
        except (eb.EnableBankingError, requests.RequestException):
            pass
    link.session_id, link.account_uid, link.state = session["session_id"], account["uid"], None
    link.iban = (account.get("account_id") or {}).get("iban")
    valid_until = (session.get("access") or {}).get("valid_until")
    link.valid_until = datetime.fromisoformat(valid_until.replace("Z", "+00:00")).replace(tzinfo=None) if valid_until else None
    if link.last_synced is None:
        link.created_at = datetime.utcnow()
    db.commit()
    return link


@router.delete("/links/{link_id}", status_code=204)
def delete_link(link_id: int, db: Session = Depends(get_db)):
    link = db.get(models.BankLink, link_id)
    if link is None:
        raise HTTPException(status_code=404, detail="Conexión no encontrada")
    if link.session_id and config() is not None:
        client, _ = _client()
        try:
            client.delete_session(link.session_id)
        except (eb.EnableBankingError, requests.RequestException):
            pass
    db.delete(link)
    db.commit()


@router.post("/sync", response_model=schemas.BankSyncResult)
def sync(db: Session = Depends(get_db)):
    if not _SYNC_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Ya hay una sincronización con los bancos en marcha")
    try:
        client, _ = _client()
        return eb.sync(db, client, date.today())
    finally:
        _SYNC_LOCK.release()


@router.get("/pending", response_model=list[schemas.BankPendingOut])
def pending(db: Session = Depends(get_db)):
    return eb.pending(db)


@router.post("/pending")
def decide(payload: list[schemas.BankDecision], db: Session = Depends(get_db)):
    try:
        return {"applied": eb.decide(db, [d.model_dump() for d in payload])}
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(e))
