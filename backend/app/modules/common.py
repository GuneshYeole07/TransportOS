import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import inspect, or_


def row(obj, exclude=("password_hash",), extra: dict | None = None) -> dict:
    out = {}
    for c in inspect(obj).mapper.column_attrs:
        k = c.key
        if k in exclude or k in ("last_location", "pickup_point", "delivery_point", "location"):
            continue
        v = getattr(obj, k)
        if isinstance(v, uuid.UUID):
            v = str(v)
        elif isinstance(v, Decimal):
            v = str(v)
        elif isinstance(v, (date, datetime)):
            v = v.isoformat()
        out[k] = v
    if extra:
        out.update(extra)
    return out


def search(stmt, q: str | None, *cols):
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(*[c.ilike(like) for c in cols]))
    return stmt


def page(db, stmt, limit: int = 100, offset: int = 0):
    limit = max(1, min(limit, 500))
    return db.scalars(stmt.limit(limit).offset(offset)).unique().all()
