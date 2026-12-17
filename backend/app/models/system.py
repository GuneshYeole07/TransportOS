import uuid
from datetime import datetime
from sqlalchemy import String, ForeignKey, Integer, DateTime, UniqueConstraint, JSON, Boolean, BigInteger, Index, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.core.db import Base, IdMixin, TimestampMixin


class AuditLog(Base):
    """Append-only. UPDATE/DELETE are blocked by a database trigger (see migration)."""
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_entity", "company_id", "entity_type", "entity_id"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    actor_label: Mapped[str | None] = mapped_column(String(120))
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(40))
    is_financial: Mapped[bool] = mapped_column(Boolean, default=False)
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Notification(Base, IdMixin, TimestampMixin):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notif_user_read", "user_id", "read_at"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30))  # ALERT|ESCALATION|EXPIRY|APPROVAL|INFO
    severity: Mapped[str] = mapped_column(String(10), default="INFO")  # INFO|WARNING|CRITICAL
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(String(800))
    link: Mapped[str | None] = mapped_column(String(200))
    dedupe_key: Mapped[str | None] = mapped_column(String(160), unique=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IntegrationConfig(Base, IdMixin, TimestampMixin):
    """Per-company channel / provider configuration. Secrets are referenced, never stored in plaintext here."""
    __tablename__ = "integration_configs"
    __table_args__ = (UniqueConstraint("company_id", "kind"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # WHATSAPP|EMAIL|SMS|GPS|OCR|BANK|LLM
    provider: Mapped[str] = mapped_column(String(40))  # meta_cloud|smtp|msg91|tesseract|...
    mode: Mapped[str] = mapped_column(String(10), default="SANDBOX")  # SANDBOX|LIVE
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sender_identity: Mapped[str | None] = mapped_column(String(160))  # from-address / WA number / SMS sender id
    settings: Mapped[dict] = mapped_column(JSON, default=dict)  # non-secret settings only
    secret_ref: Mapped[str | None] = mapped_column(String(120))  # name of env var / secret-manager key
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_result: Mapped[str | None] = mapped_column(String(300))


class IdempotencyRecord(Base, IdMixin, TimestampMixin):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("company_id", "scope", "key"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    scope: Mapped[str] = mapped_column(String(40))
    key: Mapped[str] = mapped_column(String(80))
    response: Mapped[dict] = mapped_column(JSON)


class NumberSequence(Base, IdMixin):
    __tablename__ = "number_sequences"
    __table_args__ = (UniqueConstraint("company_id", "kind", "period"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    kind: Mapped[str] = mapped_column(String(20))
    period: Mapped[str] = mapped_column(String(10))  # Indian FY e.g. 2627
    value: Mapped[int] = mapped_column(Integer, default=0)


class JobRun(Base, IdMixin, TimestampMixin):
    """Record of background job executions (reminder engine, expiry scan) for observability."""
    __tablename__ = "job_runs"
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id"))
    job: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(15))
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
