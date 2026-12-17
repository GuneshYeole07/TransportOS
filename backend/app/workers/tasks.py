import logging
from datetime import timedelta
from sqlalchemy import select
from app.core.db import SessionLocal
from app.models import Company, Trip, Notification
from app.services import collections as col
from app.services.analytics import expiries
from app.services.fmt import today_ist
from app.services.trips import refresh_delay, ACTIVE
from .celery_app import celery

log = logging.getLogger("transportos.jobs")


@celery.task(bind=True, autoretry_for=(Exception,), retry_backoff=60, max_retries=5)
def run_company_reminders(self, company_id: str):
    db = SessionLocal()
    try:
        s = col.run_engine(db, company_id)
        db.commit()
        log.info("reminders company=%s %s", company_id, s)
        return s
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@celery.task
def run_all_reminders():
    db = SessionLocal()
    try:
        for c in db.scalars(select(Company).where(Company.is_active)):
            run_company_reminders.delay(str(c.id))  # one task per tenant: isolated failures & retries
    finally:
        db.close()


@celery.task
def expiry_scan():
    db = SessionLocal()
    try:
        today = today_ist()
        for c in db.scalars(select(Company).where(Company.is_active)):
            for e in expiries(db, c.id, today, 30):
                if e["days_left"] in (30, 15, 7, 1, 0) or e["days_left"] < 0:
                    col.notify_role(db, c.id, "operations_manager", f"{e['document']} expiry: {e['name']}",
                                    f"{'Expired' if e['days_left'] < 0 else 'Expires'} on {e['expiry']}",
                                    f"/{'fleet' if e['kind'] == 'vehicle' else 'drivers'}/{e['id']}",
                                    "CRITICAL" if e["days_left"] <= 7 else "WARNING",
                                    dedupe=f"exp:{e['id']}:{e['document']}:{e['expiry']}:{min(e['days_left'], 0)}")
        db.commit()
    finally:
        db.close()


@celery.task
def delay_scan():
    db = SessionLocal()
    try:
        for t in db.scalars(select(Trip).where(Trip.status.in_(ACTIVE))):
            was = t.is_delayed
            if refresh_delay(t) and not was:
                col.notify_role(db, t.company_id, "dispatcher", f"Trip delayed: {t.trip_no}",
                                f"{t.origin} → {t.destination} past expected arrival", f"/trips/{t.id}", "WARNING",
                                dedupe=f"delay:{t.id}")
        db.commit()
    finally:
        db.close()
