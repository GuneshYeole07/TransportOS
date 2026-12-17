import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import String, ForeignKey, Integer, Date, DateTime, Numeric, UniqueConstraint, Index, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.db import Base, IdMixin, TimestampMixin

Money = Numeric(14, 2)
CHANNELS = ["WHATSAPP", "EMAIL", "SMS", "IN_APP"]


class ReminderPolicy(Base, IdMixin, TimestampMixin):
    __tablename__ = "reminder_policies"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    send_hour_ist: Mapped[int] = mapped_column(Integer, default=10)  # quiet-hours friendly send time
    skip_sundays: Mapped[bool] = mapped_column(Boolean, default=True)
    rules: Mapped[list["ReminderRule"]] = relationship(order_by="ReminderRule.offset_days", cascade="all, delete-orphan",
                                                       lazy="selectin")


class ReminderRule(Base, IdMixin, TimestampMixin):
    __tablename__ = "reminder_rules"
    __table_args__ = (UniqueConstraint("policy_id", "offset_days"),)
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reminder_policies.id", ondelete="CASCADE"), index=True)
    offset_days: Mapped[int] = mapped_column(Integer)  # negative = before due date
    stage: Mapped[str] = mapped_column(String(30))  # FRIENDLY|UPCOMING|DUE|OVERDUE|FOLLOW_UP|ESCALATION|RECOVERY
    channels: Mapped[str] = mapped_column(String(60), default="EMAIL,WHATSAPP")  # comma separated
    template_code: Mapped[str] = mapped_column(String(40))
    escalate_to_role: Mapped[str | None] = mapped_column(String(40))  # notify internal role (e.g. accounts_manager)
    priority: Mapped[str] = mapped_column(String(10), default="NORMAL")  # NORMAL|HIGH|CRITICAL
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class MessageTemplate(Base, IdMixin, TimestampMixin):
    __tablename__ = "message_templates"
    __table_args__ = (UniqueConstraint("company_id", "code", "channel"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    channel: Mapped[str] = mapped_column(String(10))
    subject: Mapped[str | None] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    provider_template_name: Mapped[str | None] = mapped_column(String(80))  # approved WhatsApp template name


class PaymentReminder(Base, IdMixin, TimestampMixin):
    __tablename__ = "payment_reminders"
    __table_args__ = (
        UniqueConstraint("dedupe_key"),
        Index("ix_reminders_due", "company_id", "status", "scheduled_for"),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    rule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reminder_rules.id", ondelete="SET NULL"))
    stage: Mapped[str] = mapped_column(String(30))
    offset_days: Mapped[int | None] = mapped_column(Integer)
    channels: Mapped[str] = mapped_column(String(60))
    scheduled_for: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="SCHEDULED")
    # SCHEDULED|SENT|PARTIAL|SUPPRESSED|CANCELLED|FAILED|HELD_FOR_REVIEW
    status_reason: Mapped[str | None] = mapped_column(String(300))
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    dedupe_key: Mapped[str] = mapped_column(String(160))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    invoice = relationship("Invoice", lazy="joined")


class CommunicationLog(Base, IdMixin, TimestampMixin):
    __tablename__ = "communication_logs"
    __table_args__ = (Index("ix_comm_invoice", "invoice_id"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    reminder_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payment_reminders.id"))
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id"))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"), index=True)
    channel: Mapped[str] = mapped_column(String(10))
    direction: Mapped[str] = mapped_column(String(10), default="OUTBOUND")
    recipient: Mapped[str | None] = mapped_column(String(200))
    subject: Mapped[str | None] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(30))
    mode: Mapped[str] = mapped_column(String(10))  # SANDBOX|LIVE
    provider_message_id: Mapped[str | None] = mapped_column(String(120))
    delivery_status: Mapped[str] = mapped_column(String(20))
    # SANDBOX_RECORDED (not delivered) | QUEUED | SENT | DELIVERED | READ | FAILED | NO_RECIPIENT
    error: Mapped[str | None] = mapped_column(String(300))
    status_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


RESPONSE_TYPES = ["PAYMENT_COMPLETED", "PAYMENT_PROMISED", "NEEDS_CLARIFICATION", "DISPUTED", "PARTIALLY_PAID"]


class CustomerResponse(Base, IdMixin, TimestampMixin):
    __tablename__ = "customer_responses"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    response_type: Mapped[str] = mapped_column(String(25))
    channel: Mapped[str] = mapped_column(String(15), default="PORTAL")  # PORTAL|PHONE|EMAIL|WHATSAPP
    responder_name: Mapped[str | None] = mapped_column(String(120))
    claimed_amount: Mapped[Decimal | None] = mapped_column(Money)
    claimed_reference: Mapped[str | None] = mapped_column(String(80))
    promised_date: Mapped[date | None] = mapped_column(Date)
    message: Mapped[str | None] = mapped_column(String(800))
    review_status: Mapped[str] = mapped_column(String(15), default="OPEN")  # OPEN|ACTIONED|CLOSED
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class PaymentPromise(Base, IdMixin, TimestampMixin):
    __tablename__ = "payment_promises"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    response_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customer_responses.id"))
    promised_date: Mapped[date] = mapped_column(Date)
    promised_amount: Mapped[Decimal | None] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(10), default="OPEN")  # OPEN|KEPT|BROKEN|CANCELLED
    follow_up_on: Mapped[date | None] = mapped_column(Date)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
