import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from sqlalchemy import inspect
from sqlalchemy.orm import Session
from app.models import AuditLog


def _plain(v):
    if isinstance(v, (uuid.UUID, Decimal)):
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


def snapshot(obj, fields: list[str] | None = None) -> dict:
    cols = fields or [c.key for c in inspect(obj).mapper.column_attrs]
    return {c: _plain(getattr(obj, c, None)) for c in cols if not c.endswith("_location") and c not in
            ("password_hash", "location", "pickup_point", "delivery_point", "last_location")}


def audit(db: Session, ctx, entity_type: str, entity_id, action: str, before: dict | None = None,
          after: dict | None = None, financial: bool = False, company_id=None, actor: str | None = None):
    db.add(AuditLog(
        company_id=company_id or (ctx.company_id if ctx else None),
        user_id=ctx.user.id if ctx else None,
        actor_label=actor or (ctx.user.full_name if ctx else "system"),
        entity_type=entity_type, entity_id=str(entity_id), action=action, is_financial=financial,
        before=before, after=after, ip=getattr(ctx, "ip", None) if ctx else None,
        created_at=datetime.now(timezone.utc),
    ))
