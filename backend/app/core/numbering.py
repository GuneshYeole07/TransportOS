from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import NumberSequence, Company

PREFIX = {"ORDER": "ORD", "TRIP": "TRP", "LR": "LR", "INVOICE": "INV", "DOC": "DOC", "PAYMENT": "RCPT", "POD": "POD"}


def indian_fy(d: date) -> str:
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def next_number(db: Session, company_id, kind: str, on: date | None = None) -> str:
    """Gap-free per-company, per-financial-year sequence (row-locked). GST requires unique sequential invoice nos."""
    period = indian_fy(on or date.today())
    seq = db.execute(select(NumberSequence).where(NumberSequence.company_id == company_id, NumberSequence.kind == kind,
                                                  NumberSequence.period == period).with_for_update()).scalar_one_or_none()
    if seq is None:
        seq = NumberSequence(company_id=company_id, kind=kind, period=period, value=0)
        db.add(seq)
        db.flush()
    seq.value += 1
    code = db.get(Company, company_id).code
    return f"{code}/{PREFIX[kind]}/{period}/{seq.value:05d}"
