"""MyInvestor sync (source of truth for its funds, see myinvestor_sync).

Credentials come from the environment (MYINVESTOR_USER / MYINVESTOR_PASSWORD) or from
backend/.env.myinvestor, a local file that git and Docker ignore — so syncing
only works on the machine that has it. They are never sent to the browser, logged, or
written to the database. Only the device id is stored (Setting), so MyInvestor
recognises this app and asks for SMS less often. The session token is kept in
backend/.env.myinvestor.session (local, ignored like the env file) and reused until
MyInvestor rejects it: every fresh login counts towards its captcha limit."""

import os
import threading
from datetime import date
from pathlib import Path

import requests
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..myinvestor_client import MyInvestorClient, MyInvestorError
from ..myinvestor_sync import apply, fetch
from . import backup as backup_router

router = APIRouter(prefix="/api/myinvestor", tags=["myinvestor"])

ENV_FILE = Path(__file__).resolve().parents[2] / ".env.myinvestor"
SESSION_FILE = Path(__file__).resolve().parents[2] / ".env.myinvestor.session"
# ponytail: process-wide lock, enough for one uvicorn worker; a DB advisory lock if this ever runs multi-process
_SYNC_LOCK = threading.Lock()


def read_env(env_file: Path, prefix: str) -> dict[str, str]:
    """KEY=value pairs from a local env file, overridden by real env vars starting with prefix."""
    values = {}
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and not key.startswith("#"):
                values[key.strip()] = value.strip().strip("'\"")
    values.update({k: v for k, v in os.environ.items() if k.startswith(prefix)})
    return values


def stored_credentials(env_file: Path = ENV_FILE) -> tuple[str, str] | None:
    """(user, password) from the environment, else from the local env file. Real env wins."""
    values = read_env(env_file, "MYINVESTOR_")
    user, password = values.get("MYINVESTOR_USER"), values.get("MYINVESTOR_PASSWORD")
    return (user, password) if user and password else None


def load_session() -> str | None:
    return SESSION_FILE.read_text().strip() or None if SESSION_FILE.is_file() else None


def save_session(token: str) -> None:
    fd = os.open(SESSION_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token)


def _fetch_with_saved_session(client: MyInvestorClient):
    """MyInvestor data using the saved session, or None when there is none or it expired."""
    token = load_session()
    if not token:
        return None
    client.token = token
    try:
        return fetch(client, date.today())
    except MyInvestorError as e:
        if e.status_code != 401:
            raise
        SESSION_FILE.unlink(missing_ok=True)
        client.token = None
        return None


def _device_id(db: Session) -> str | None:
    s = db.get(models.Setting, "myinvestor_device_id")
    return s.value if s and s.value else None


@router.post("/sync", response_model=schemas.MyInvestorSyncResult)
def sync(payload: schemas.MyInvestorSyncRequest, db: Session = Depends(get_db)):
    if not _SYNC_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Ya hay una sincronización con MyInvestor en marcha")
    try:
        return _sync(payload, db)
    finally:
        _SYNC_LOCK.release()


def _sync(payload: schemas.MyInvestorSyncRequest, db: Session) -> schemas.MyInvestorSyncResult:
    creds = stored_credentials()
    if creds is None:
        raise HTTPException(
            status_code=422,
            detail="Faltan MYINVESTOR_USER y MYINVESTOR_PASSWORD en backend/.env.myinvestor (solo funciona en el equipo que tiene ese fichero)",
        )

    client = MyInvestorClient(device_id=_device_id(db))
    if _device_id(db) is None:
        db.add(models.Setting(key="myinvestor_device_id", value=client.device_id))
        db.commit()

    try:
        data = None if payload.code else _fetch_with_saved_session(client)
        if data is None:
            result = client.login(*creds, payload.process_id, payload.code)
            if result.status != "ok":
                return schemas.MyInvestorSyncResult(status=result.status, process_id=result.process_id, message=result.message)
            save_session(client.token)
            data = fetch(client, date.today())
        positions, orders = data
    except (MyInvestorError, requests.RequestException) as e:
        return schemas.MyInvestorSyncResult(status="error", message=f"MyInvestor no respondió como se esperaba ({e})")

    def backup() -> None:
        backup_router._dump(backup_router.BACKUP_DIR / backup_router._timestamped_name(), db)

    summary = apply(db, positions, orders, date.today(), backup)
    return schemas.MyInvestorSyncResult(status="ok", summary=schemas.MyInvestorSyncSummary(**summary))
