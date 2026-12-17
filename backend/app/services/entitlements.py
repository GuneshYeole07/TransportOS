"""Commercial entitlement layer: features/limits come from the company's plan (data), not code branches."""
from fastapi import HTTPException
from sqlalchemy import select
from app.models import Company, PlanEntitlement


def entitlements(db, company_id) -> dict:
    c = db.get(Company, company_id)
    if not c or not c.plan_id:
        return {}
    return {e.feature: {"enabled": e.enabled, "limit": e.limit_value}
            for e in db.scalars(select(PlanEntitlement).where(PlanEntitlement.plan_id == c.plan_id))}


def has_feature(db, company_id, feature: str) -> bool:
    e = entitlements(db, company_id).get(feature)
    return bool(e and e["enabled"])


def require_feature(db, company_id, feature: str):
    if not has_feature(db, company_id, feature):
        raise HTTPException(402, f"Your plan does not include '{feature}'. Contact your administrator to upgrade.")


def check_limit(db, company_id, feature: str, requested: int):
    e = entitlements(db, company_id).get(feature)
    if e and e["limit"] is not None and requested > e["limit"]:
        raise HTTPException(402, f"Plan limit reached for {feature} ({e['limit']}).")
