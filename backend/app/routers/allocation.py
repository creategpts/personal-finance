"""Tags and target weights: each Tag gets a share of the portfolio and each investment a
share of its tag; the investment's portfolio target_weight is derived from both on save."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db

router = APIRouter(prefix="/api/allocation", tags=["allocation"])


def _current(db: Session) -> schemas.Allocation:
    tags = db.query(models.Tag).order_by(models.Tag.target_weight.desc(), models.Tag.name).all()
    return schemas.Allocation(
        tags=[schemas.TagIn(name=t.name, target_weight=t.target_weight) for t in tags],
        items=[
            schemas.AllocationItem(investment_id=i.id, tag=i.tag, tag_weight=i.tag_weight)
            for i in db.query(models.Investment).order_by(models.Investment.id)
        ],
    )


@router.get("", response_model=schemas.Allocation)
def get_allocation(db: Session = Depends(get_db)):
    return _current(db)


@router.put("", response_model=schemas.Allocation)
def save_allocation(payload: schemas.Allocation, db: Session = Depends(get_db)):
    shares = {}
    for t in payload.tags:
        name = t.name.strip()
        if not name or name in shares:
            raise HTTPException(status_code=422, detail=f"Etiqueta vacía o repetida: «{name}»")
        shares[name] = t.target_weight
    investments = {i.id: i for i in db.query(models.Investment)}
    for item in payload.items:
        inv = investments.get(item.investment_id)
        tag = (item.tag or "").strip() or None
        if inv is None:
            raise HTTPException(status_code=404, detail=f"Inversión {item.investment_id} no encontrada")
        if tag is not None and tag not in shares:
            raise HTTPException(status_code=422, detail=f"La etiqueta «{tag}» no existe")
        inv.tag, inv.tag_weight = tag, item.tag_weight if tag else 0
    for inv in investments.values():
        if inv.tag not in shares:
            inv.tag, inv.tag_weight = None, 0
        inv.target_weight = round(shares[inv.tag] * inv.tag_weight / 100, 4) if inv.tag else 0
    db.query(models.Tag).delete()
    db.add_all(models.Tag(name=n, target_weight=w) for n, w in shares.items())
    db.commit()
    return _current(db)
