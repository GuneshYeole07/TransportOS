"""Payment reminder & recovery engine.

Guarantees:
* Reminders are planned from configurable policy rules (offset days relative to the due date).
* A dedupe key (invoice, rule, due date) makes planning idempotent; a per-invoice-per-day guard prevents double contact.
* Paid/cancelled invoices stop reminders. Active disputes HOLD reminders for human review.
* Customer claims ("I have paid") never mark an invoice paid: they pause reminders briefly while accounts verify.
* Sandbox channels record messages and say so; nothing is reported as delivered unless a provider confirms it.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.core.audit import audit
from app.core.config import get_settings
from app.integrations.channels import adapter_for
from app.models import (Invoice, Customer, Company, ReminderPolicy, ReminderRule, MessageTemplate, PaymentReminder,
                        CommunicationLog, CustomerResponse, PaymentPromise, Dispute, IntegrationConfig, User, Role,
                        Notification, JobRun)
from app.services.fmt import inr, dmy, today_ist
from app.services.invoicing import COLLECTIBLE, refresh_status, overdue_days, has_open_dispute, event

DEFAULT_RULES = [
    (-7, "FRIENDLY", "EMAIL,WHATSAPP", "friendly", None, "NORMAL"),
    (-3, "UPCOMING", "EMAIL,WHATSAPP", "upcoming", None, "NORMAL"),
    (0, "DUE", "EMAIL,WHATSAPP,SMS", "due", None, "NORMAL"),
    (1, "OVERDUE", "EMAIL,WHATSAPP", "overdue", None, "NORMAL"),
    (7, "FOLLOW_UP", "EMAIL,WHATSAPP", "follow_up", None, "HIGH"),
    (15, "ESCALATION", "EMAIL,WHATSAPP,IN_APP", "escalation", "accounts_manager", "HIGH"),
    (30, "RECOVERY", "EMAIL,WHATSAPP,IN_APP", "recovery", "owner", "CRITICAL"),
]

DEFAULT_TEMPLATES = {
    "friendly": ("Upcoming payment: {invoice_no}",
                 "Dear {customer_name},\nThis is a friendly reminder that invoice {invoice_no} dated {invoice_date} for "
                 "{amount_due} is due on {due_date}.\n{payment_instructions}\nView invoice & POD: {portal_link}\n"
                 "Regards, {company_name}"),
    "upcoming": ("Payment due in 3 days: {invoice_no}",
                 "Dear {customer_name},\nInvoice {invoice_no} ({amount_due}) falls due on {due_date}.\n"
                 "{payment_instructions}\nInvoice & supporting documents: {portal_link}\n{company_name}"),
    "due": ("Payment due today: {invoice_no}",
            "Dear {customer_name},\nInvoice {invoice_no} for {amount_due} is due today ({due_date}).\n"
            "{payment_instructions}\nIf already paid, please share the UTR here: {portal_link}\n{company_name}"),
    "overdue": ("Overdue: {invoice_no}",
                "Dear {customer_name},\nInvoice {invoice_no} ({amount_due}) was due on {due_date} and is now "
                "{days_overdue} day(s) overdue. Kindly arrange payment or let us know your payment date: {portal_link}\n"
                "{company_name}"),
    "follow_up": ("Follow-up: {invoice_no} overdue {days_overdue} days",
                  "Dear {customer_name},\nWe have not yet received payment of {amount_due} against invoice "
                  "{invoice_no} (due {due_date}). Please confirm a payment date or raise any query: {portal_link}\n"
                  "{company_name}"),
    "escalation": ("Escalation: {invoice_no} overdue {days_overdue} days",
                   "Dear {customer_name},\nInvoice {invoice_no} for {amount_due} is {days_overdue} days overdue. "
                   "Our accounts manager will contact you. Documents: {documents_link}\n{company_name}"),
    "recovery": ("Final notice: {invoice_no}",
                 "Dear {customer_name},\nInvoice {invoice_no} ({amount_due}) is {days_overdue} days overdue. "
                 "Please settle immediately to avoid service hold. {portal_link}\n{company_name}"),
    "manual": ("Regarding invoice {invoice_no}",
               "Dear {customer_name},\nOutstanding on invoice {invoice_no}: {amount_due} (due {due_date}).\n"
               "{payment_instructions}\n{portal_link}\n{company_name}"),
    "promise_broken": ("Payment commitment missed: {invoice_no}",
                       "Dear {customer_name},\nWe had noted your commitment to pay invoice {invoice_no} by "
                       "{promised_date}, but have not yet received {amount_due}. Please update us: {portal_link}\n"
                       "{company_name}"),
}
OVERDUE_STAGES = {"OVERDUE", "FOLLOW_UP", "ESCALATION", "RECOVERY", "PROMISE_FOLLOW_UP"}


# ---------- setup ----------
def ensure_defaults(db: Session, company_id):
    pol = db.scalar(select(ReminderPolicy).where(ReminderPolicy.company_id == company_id, ReminderPolicy.is_default))
    if not pol:
        pol = ReminderPolicy(company_id=company_id, name="Standard collection policy", is_default=True)
        for off, stage, ch, tpl, esc, pr in DEFAULT_RULES:
            pol.rules.append(ReminderRule(offset_days=off, stage=stage, channels=ch, template_code=tpl,
                                          escalate_to_role=esc, priority=pr))
        db.add(pol)
    have = {(t.code, t.channel) for t in db.scalars(select(MessageTemplate).where(MessageTemplate.company_id == company_id))}
    for code, (subj, body) in DEFAULT_TEMPLATES.items():
        for ch in ("EMAIL", "WHATSAPP", "SMS", "IN_APP"):
            if (code, ch) not in have:
                b = body if ch == "EMAIL" else body.replace("\n", " ")
                db.add(MessageTemplate(company_id=company_id, code=code, channel=ch,
                                       subject=subj if ch == "EMAIL" else None, body=b))
    db.flush()
    return pol


def policy_for(db, customer: Customer) -> ReminderPolicy | None:
    if customer.reminder_policy_id:
        p = db.get(ReminderPolicy, customer.reminder_policy_id)
        if p and p.active:
            return p
    return db.scalar(select(ReminderPolicy).where(ReminderPolicy.company_id == customer.company_id,
                                                  ReminderPolicy.is_default, ReminderPolicy.active))


# ---------- planning ----------
def plan_reminders(db: Session, inv: Invoice, today: date | None = None) -> int:
    """(Re)build the schedule for an invoice. Unsent automatic reminders are replaced; sent history is kept."""
    today = today or today_ist()
    for r in db.scalars(select(PaymentReminder).where(PaymentReminder.invoice_id == inv.id,
                                                     PaymentReminder.status == "SCHEDULED",
                                                     PaymentReminder.is_manual.is_(False))):
        db.delete(r)
    db.flush()
    if inv.workflow_status not in COLLECTIBLE or inv.balance_due <= 0 or inv.status in ("PAID", "CANCELLED"):
        return 0
    customer = db.get(Customer, inv.customer_id)
    pol = policy_for(db, customer)
    if not pol:
        return 0
    rules = [r for r in pol.rules if r.active]
    planned = 0
    past = [r for r in rules if inv.due_date + timedelta(days=r.offset_days) < today]
    latest_past = max(past, key=lambda r: r.offset_days) if past else None
    for rule in rules:
        when = inv.due_date + timedelta(days=rule.offset_days)
        key = f"{inv.id}:{rule.id}:{inv.due_date.isoformat()}"
        if db.scalar(select(PaymentReminder.id).where(PaymentReminder.dedupe_key == key)):
            continue  # already sent/handled for this rule & due date
        if when < today:
            if rule is not latest_past:
                continue  # stale stage: skip silently rather than flood the customer
            when = today  # catch up with only the most relevant missed stage
        db.add(PaymentReminder(company_id=inv.company_id, invoice_id=inv.id, rule_id=rule.id, stage=rule.stage,
                               offset_days=rule.offset_days, channels=rule.channels, scheduled_for=when,
                               dedupe_key=key))
        planned += 1
    db.flush()
    return planned


def replan_company(db, company_id, today=None) -> int:
    n = 0
    for inv in db.scalars(select(Invoice).where(Invoice.company_id == company_id,
                                               Invoice.workflow_status.in_(COLLECTIBLE), Invoice.balance_due > 0)):
        n += plan_reminders(db, inv, today)
    return n


# ---------- rendering ----------
def render(db, inv: Invoice, template_code: str, channel: str, extra: dict | None = None) -> tuple[str | None, str]:
    tpl = db.scalar(select(MessageTemplate).where(MessageTemplate.company_id == inv.company_id,
                                                  MessageTemplate.code == template_code,
                                                  MessageTemplate.channel == channel))
    subj, body = (tpl.subject, tpl.body) if tpl else DEFAULT_TEMPLATES.get(template_code, DEFAULT_TEMPLATES["manual"])
    company = db.get(Company, inv.company_id)
    customer = db.get(Customer, inv.customer_id)
    base = get_settings().public_base_url
    vals = {
        "customer_name": customer.contact_name or customer.name, "invoice_no": inv.invoice_no,
        "amount_due": inr(inv.balance_due), "invoice_total": inr(inv.total_amount),
        "invoice_date": dmy(inv.invoice_date), "due_date": dmy(inv.due_date), "days_overdue": overdue_days(inv),
        "payment_instructions": f"Pay to {company.bank_name or ''} A/c {company.bank_account or '-'}, IFSC "
                                f"{company.bank_ifsc or '-'} or UPI {company.upi_id or '-'} quoting {inv.invoice_no}.",
        "portal_link": f"{base}/pay/{inv.portal_token}", "documents_link": f"{base}/pay/{inv.portal_token}#documents",
        "company_name": company.name, "promised_date": "",
    }
    vals.update(extra or {})

    class SafeDict(dict):
        def __missing__(self, k):
            return "{" + k + "}"
    return (subj.format_map(SafeDict(vals)) if subj else None), body.format_map(SafeDict(vals))


def recipient_for(customer: Customer, channel: str) -> str | None:
    return {"EMAIL": customer.accounts_email or customer.contact_email, "WHATSAPP": customer.whatsapp_number,
            "SMS": customer.contact_phone, "IN_APP": "internal"}.get(channel)


def notify_role(db, company_id, role_code: str, title: str, body: str, link: str, severity="WARNING", dedupe=None):
    users = db.scalars(select(User).join(Role).where(User.company_id == company_id, Role.code == role_code,
                                                     User.is_active)).all()
    for u in users:
        key = f"{dedupe}:{u.id}" if dedupe else None
        if key and db.scalar(select(Notification.id).where(Notification.dedupe_key == key)):
            continue
        db.add(Notification(company_id=company_id, user_id=u.id, kind="ESCALATION", severity=severity, title=title,
                            body=body, link=link, dedupe_key=key))


def _send(db, inv: Invoice, reminder: PaymentReminder | None, channels: list[str], template_code: str,
          extra=None) -> list[CommunicationLog]:
    customer = db.get(Customer, inv.customer_id)
    cfgs = {c.kind: c for c in db.scalars(select(IntegrationConfig).where(IntegrationConfig.company_id == inv.company_id))}
    logs = []
    for ch in channels:
        subj, body = render(db, inv, template_code, ch, extra)
        if ch == "IN_APP":
            # internal visibility for the collections team (customers see reminders via email/WA/SMS)
            notify_role(db, inv.company_id, "accounts_manager", subj or f"Reminder sent: {inv.invoice_no}", body,
                        f"/invoices/{inv.id}", "INFO")
        adapter, mode = adapter_for(ch, cfgs.get(ch))
        rcpt = recipient_for(customer, ch)
        res = adapter.send(rcpt, subj, body)
        log = CommunicationLog(company_id=inv.company_id, reminder_id=reminder.id if reminder else None,
                               invoice_id=inv.id, customer_id=inv.customer_id, channel=ch, recipient=rcpt,
                               subject=subj, body=body, provider=getattr(adapter, "provider", "sandbox"), mode=mode,
                               provider_message_id=res.provider_message_id, delivery_status=res.delivery_status,
                               error=res.error, status_updated_at=datetime.now(timezone.utc))
        db.add(log)
        logs.append(log)
    return logs


# ---------- guards ----------
def guard(db, inv: Invoice, stage: str, today: date, manual=False) -> tuple[str, str] | None:
    """Returns (status, reason) when a reminder must NOT go out."""
    refresh_status(db, inv, today)
    if inv.status in ("PAID", "CANCELLED") or inv.balance_due <= 0:
        return "CANCELLED", f"Invoice is {inv.status.lower()}"
    if inv.workflow_status not in COLLECTIBLE:
        return "CANCELLED", "Invoice not yet submitted to customer"
    if has_open_dispute(db, inv):
        return "HELD_FOR_REVIEW", "Active dispute: reminder held for human review"
    customer = db.get(Customer, inv.customer_id)
    if not customer.reminders_enabled and not manual:
        return "SUPPRESSED", "Reminders disabled for this customer"
    promise = db.scalar(select(PaymentPromise).where(PaymentPromise.invoice_id == inv.id, PaymentPromise.status == "OPEN",
                                                    PaymentPromise.promised_date >= today))
    if promise and stage in OVERDUE_STAGES and not manual:
        return "SUPPRESSED", f"Customer committed to pay by {dmy(promise.promised_date)}"
    already = db.scalar(select(func.count()).select_from(PaymentReminder).where(
        PaymentReminder.invoice_id == inv.id, PaymentReminder.status.in_(["SENT", "PARTIAL"]),
        func.date(PaymentReminder.sent_at) == today))
    if already and not manual:
        return "SUPPRESSED", "Customer already contacted today (duplicate prevention)"
    return None


# ---------- engine ----------
def _settle_promises(db, company_id, today):
    out = {"kept": 0, "broken": 0}
    for p in db.scalars(select(PaymentPromise).where(PaymentPromise.company_id == company_id,
                                                    PaymentPromise.status == "OPEN")):
        inv = db.get(Invoice, p.invoice_id)
        refresh_status(db, inv, today)
        if inv.status == "PAID":
            p.status, p.closed_at = "KEPT", datetime.now(timezone.utc)
            out["kept"] += 1
        elif p.promised_date < today:
            p.status, p.closed_at = "BROKEN", datetime.now(timezone.utc)
            p.follow_up_on = today
            out["broken"] += 1
            key = f"{inv.id}:promise:{p.id}"
            if not db.scalar(select(PaymentReminder.id).where(PaymentReminder.dedupe_key == key)):
                db.add(PaymentReminder(company_id=company_id, invoice_id=inv.id, stage="PROMISE_FOLLOW_UP",
                                       channels="EMAIL,WHATSAPP,IN_APP", scheduled_for=today, dedupe_key=key,
                                       status_reason=f"Promise for {dmy(p.promised_date)} missed"))
            event(db, inv, None, "promise_broken", detail=f"Promised {dmy(p.promised_date)}")
    db.flush()
    return out


def run_engine(db: Session, company_id, today: date | None = None, ctx=None) -> dict:
    today = today or today_ist()
    run = JobRun(company_id=company_id, job="reminder_engine", status="RUNNING")
    db.add(run)
    summary = {"date": today.isoformat(), "invoices_refreshed": 0, "sent": 0, "held": 0, "suppressed": 0,
               "cancelled": 0, "deferred": 0, "failed": 0, "escalations": 0}
    # 1. refresh statuses (overdue etc.) and make sure schedules exist
    for inv in db.scalars(select(Invoice).where(Invoice.company_id == company_id,
                                               Invoice.workflow_status.in_(COLLECTIBLE))):
        refresh_status(db, inv, today)
        summary["invoices_refreshed"] += 1
        if inv.balance_due > 0 and not db.scalar(select(PaymentReminder.id).where(PaymentReminder.invoice_id == inv.id)):
            plan_reminders(db, inv, today)
    summary.update({f"promises_{k}": v for k, v in _settle_promises(db, company_id, today).items()})
    # 2. process due reminders
    due = db.scalars(select(PaymentReminder).where(PaymentReminder.company_id == company_id,
                                                  PaymentReminder.status.in_(["SCHEDULED", "HELD_FOR_REVIEW"]),
                                                  PaymentReminder.scheduled_for <= today)
                     .order_by(PaymentReminder.scheduled_for)).all()
    for rem in due:
        inv = db.get(Invoice, rem.invoice_id)
        rule = db.get(ReminderRule, rem.rule_id) if rem.rule_id else None
        pol = db.get(ReminderPolicy, rule.policy_id) if rule else None
        if pol and pol.skip_sundays and today.weekday() == 6:
            rem.scheduled_for = today + timedelta(days=1)
            summary["deferred"] += 1
            continue
        g = guard(db, inv, rem.stage, today)
        if g:
            rem.status, rem.status_reason = g
            key = {"HELD_FOR_REVIEW": "held", "SUPPRESSED": "suppressed", "CANCELLED": "cancelled"}[g[0]]
            summary[key] += 1
            if g[0] == "SUPPRESSED" and "already contacted" in g[1]:
                rem.status, rem.scheduled_for = "SCHEDULED", today + timedelta(days=1)  # retry tomorrow
            continue
        tpl = rule.template_code if rule else ("promise_broken" if rem.stage == "PROMISE_FOLLOW_UP" else "manual")
        extra = {}
        if rem.stage == "PROMISE_FOLLOW_UP":
            p = db.scalar(select(PaymentPromise).where(PaymentPromise.invoice_id == inv.id)
                          .order_by(PaymentPromise.promised_date.desc()))
            extra["promised_date"] = dmy(p.promised_date) if p else ""
        logs = _send(db, inv, rem, rem.channels.split(","), tpl, extra)
        ok = [l for l in logs if l.delivery_status in ("SANDBOX_RECORDED", "QUEUED", "SENT", "DELIVERED")]
        rem.status = "SENT" if len(ok) == len(logs) else ("PARTIAL" if ok else "FAILED")
        rem.status_reason = None if rem.status == "SENT" else "; ".join(
            f"{l.channel}: {l.error or l.delivery_status}" for l in logs if l not in ok)
        rem.sent_at = datetime.now(timezone.utc)
        summary["sent" if ok else "failed"] += 1
        event(db, inv, None, "reminder", detail=f"{rem.stage} via {rem.channels}")
        if rule and rule.escalate_to_role:
            customer = db.get(Customer, inv.customer_id)
            notify_role(db, company_id, rule.escalate_to_role,
                        f"{rule.priority.title()} recovery: {inv.invoice_no} ({overdue_days(inv, today)}d overdue)",
                        f"{customer.name} owes {inr(inv.balance_due)}. Stage: {rule.stage}.", f"/invoices/{inv.id}",
                        "CRITICAL" if rule.priority == "CRITICAL" else "WARNING", dedupe=f"esc:{rem.id}")
            summary["escalations"] += 1
    run.status, run.summary, run.finished_at = "SUCCESS", summary, datetime.now(timezone.utc)
    db.flush()
    return summary


def send_manual(db, ctx, inv: Invoice, channels: list[str], template_code="manual", override_dispute=False,
                override_reason: str | None = None) -> PaymentReminder:
    today = today_ist()
    g = guard(db, inv, "MANUAL", today, manual=True)
    if g and g[0] == "HELD_FOR_REVIEW":
        if not (override_dispute and override_reason and "collections.configure" in ctx.perms):
            raise HTTPException(409, "Invoice has an active dispute. An accounts manager must review and give a reason to override.")
        audit(db, ctx, "invoice", inv.id, "reminder_dispute_override", after={"reason": override_reason})
    elif g:
        raise HTTPException(409, g[1])
    rem = PaymentReminder(company_id=inv.company_id, invoice_id=inv.id, stage="MANUAL", channels=",".join(channels),
                          scheduled_for=today, is_manual=True, triggered_by=ctx.user.id,
                          dedupe_key=f"{inv.id}:manual:{datetime.now(timezone.utc).timestamp()}")
    db.add(rem)
    db.flush()
    logs = _send(db, inv, rem, channels, template_code)
    ok = [l for l in logs if l.delivery_status not in ("FAILED", "NO_RECIPIENT")]
    rem.status = "SENT" if len(ok) == len(logs) else ("PARTIAL" if ok else "FAILED")
    rem.sent_at = datetime.now(timezone.utc)
    event(db, inv, ctx, "reminder", detail=f"Manual reminder via {', '.join(channels)}")
    audit(db, ctx, "invoice", inv.id, "manual_reminder", after={"channels": channels})
    return rem


# ---------- customer responses ----------
def record_response(db, inv: Invoice, rtype: str, *, channel="PORTAL", name=None, amount=None, reference=None,
                    promised_date=None, message=None, ctx=None) -> CustomerResponse:
    today = today_ist()
    resp = CustomerResponse(company_id=inv.company_id, invoice_id=inv.id, response_type=rtype, channel=channel,
                            responder_name=name, claimed_amount=amount, claimed_reference=reference,
                            promised_date=promised_date, message=message, recorded_by=ctx.user.id if ctx else None)
    db.add(resp)
    db.flush()
    link = f"/invoices/{inv.id}"
    if rtype == "PAYMENT_PROMISED":
        if not promised_date or promised_date < today:
            raise HTTPException(422, "A future payment date is required")
        for p in db.scalars(select(PaymentPromise).where(PaymentPromise.invoice_id == inv.id, PaymentPromise.status == "OPEN")):
            p.status = "CANCELLED"  # superseded by the new commitment
        db.add(PaymentPromise(company_id=inv.company_id, invoice_id=inv.id, response_id=resp.id,
                              promised_date=promised_date, promised_amount=amount,
                              follow_up_on=promised_date + timedelta(days=1)))
    elif rtype in ("PAYMENT_COMPLETED", "PARTIALLY_PAID"):
        # Claim only: pause overdue reminders for 3 days while accounts verify against the bank.
        db.add(PaymentPromise(company_id=inv.company_id, invoice_id=inv.id, response_id=resp.id,
                              promised_date=today + timedelta(days=3), promised_amount=amount,
                              follow_up_on=today + timedelta(days=3)))
        notify_role(db, inv.company_id, "accounts_manager", f"Payment claimed on {inv.invoice_no}",
                    f"Customer reports {'partial ' if rtype == 'PARTIALLY_PAID' else ''}payment"
                    f"{' of ' + inr(amount) if amount else ''} (ref {reference or '-'}). Verify against bank before "
                    f"marking paid.", link, "INFO")
    elif rtype == "DISPUTED":
        db.add(Dispute(company_id=inv.company_id, invoice_id=inv.id, raised_by="CUSTOMER", category="OTHER",
                       description=message or "Disputed via portal", disputed_amount=amount))
        notify_role(db, inv.company_id, "accounts_manager", f"Invoice disputed: {inv.invoice_no}", message or "", link,
                    "WARNING")
    elif rtype == "NEEDS_CLARIFICATION":
        notify_role(db, inv.company_id, "accounts_manager", f"Clarification requested: {inv.invoice_no}",
                    message or "", link, "INFO")
    db.flush()
    refresh_status(db, inv, today)
    event(db, inv, ctx, "customer_response", detail=f"{rtype}{': ' + message if message else ''}"[:500])
    if ctx:
        audit(db, ctx, "invoice", inv.id, "customer_response", after={"type": rtype, "ref": reference})
    else:
        audit(db, None, "invoice", inv.id, "customer_response", after={"type": rtype, "ref": reference},
              company_id=inv.company_id, actor=f"customer:{name or 'portal'}")
    return resp
