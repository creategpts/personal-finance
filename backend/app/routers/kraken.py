"""Kraken Pro sync (source of truth for its crypto, see kraken_sync).

Credentials come from the environment (KRAKEN_API_KEY / KRAKEN_API_SECRET) or from
backend/.env.kraken, a local file that git, Docker and Vercel all ignore — so syncing only
works on the machine that has it. They are never sent to the browser, logged, or stored."""

import threading
from datetime import date
from pathlib import Path

import requests
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..kraken_sync import KrakenClient, KrakenError, apply, fetch
from . import backup as backup_router
from .myinvestor import ENV_FILE, read_env

router = APIRouter(prefix="/api/kraken", tags=["kraken"])

# ponytail: process-wide lock, enough for one uvicorn worker; a DB advisory lock if this ever runs multi-process
_SYNC_LOCK = threading.Lock()


KRAKEN_ENV_FILE = ENV_FILE.parent / ".env.kraken"


def stored_credentials(env_file: Path = KRAKEN_ENV_FILE) -> tuple[str, str] | None:
    """(key, secret) from the environment, else from the local env file. Real env wins."""
    values = read_env(env_file, "KRAKEN_")
    key, secret = values.get("KRAKEN_API_KEY"), values.get("KRAKEN_API_SECRET")
    return (key, secret) if key and secret else None


@router.post("/sync", response_model=schemas.SyncResult)
def sync(db: Session = Depends(get_db)):
    if not _SYNC_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Ya hay una sincronización con Kraken en marcha")
    try:
        return _sync(db)
    finally:
        _SYNC_LOCK.release()


def _sync(db: Session) -> schemas.SyncResult:
    creds = stored_credentials()
    if creds is None:
        raise HTTPException(
            status_code=422,
            detail="Faltan KRAKEN_API_KEY y KRAKEN_API_SECRET en backend/.env.kraken (solo funciona en el equipo que tiene ese fichero)",
        )
    try:
        held, ledger, prices = fetch(KrakenClient(*creds))
    except (KrakenError, requests.RequestException, KeyError, ValueError) as e:
        return schemas.SyncResult(status="error", message=f"Kraken no respondió como se esperaba ({e})")

    def backup() -> None:
        backup_router._dump(backup_router.BACKUP_DIR / backup_router._timestamped_name(), db)

    summary = apply(db, held, ledger, prices, date.today(), backup)
    return schemas.SyncResult(status="ok", summary=schemas.MyInvestorSyncSummary(**summary))
