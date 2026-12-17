"""Outbound messaging adapters. SANDBOX mode records the message but never claims delivery."""
import smtplib
import uuid
from dataclasses import dataclass
from email.message import EmailMessage
import os


@dataclass
class SendResult:
    delivery_status: str  # SANDBOX_RECORDED | QUEUED | SENT | FAILED | NO_RECIPIENT
    provider_message_id: str | None = None
    error: str | None = None


class SandboxAdapter:
    def __init__(self, channel: str, provider: str):
        self.channel, self.provider = channel, provider

    def send(self, recipient, subject, body) -> SendResult:
        if not recipient:
            return SendResult("NO_RECIPIENT", error="No recipient configured for customer")
        return SendResult("SANDBOX_RECORDED", f"sandbox-{uuid.uuid4().hex[:12]}")


class InAppAdapter:
    provider = "in_app"

    def send(self, recipient, subject, body) -> SendResult:
        return SendResult("SENT", f"inapp-{uuid.uuid4().hex[:12]}")


class SmtpEmailAdapter:  # pragma: no cover - requires real SMTP credentials
    provider = "smtp"

    def __init__(self, cfg):
        self.cfg = cfg

    def send(self, recipient, subject, body) -> SendResult:
        if not recipient:
            return SendResult("NO_RECIPIENT")
        pw = os.environ.get(self.cfg.secret_ref or "", "")
        st = self.cfg.settings or {}
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.cfg.sender_identity, recipient, subject or "Payment reminder"
        msg.set_content(body)
        try:
            with smtplib.SMTP(st.get("host"), int(st.get("port", 587)), timeout=15) as s:
                s.starttls()
                s.login(st.get("username"), pw)
                s.send_message(msg)
            return SendResult("SENT", msg.get("Message-ID"))
        except Exception as e:
            return SendResult("FAILED", error=str(e)[:300])


class MetaWhatsAppAdapter:  # pragma: no cover - requires a Meta WABA, approved templates and a token
    provider = "meta_cloud"

    def __init__(self, cfg):
        self.cfg = cfg

    def send(self, recipient, subject, body) -> SendResult:
        import httpx
        token = os.environ.get(self.cfg.secret_ref or "", "")
        phone_id = (self.cfg.settings or {}).get("phone_number_id")
        if not (token and phone_id and recipient):
            return SendResult("FAILED", error="WhatsApp not fully configured")
        r = httpx.post(f"https://graph.facebook.com/v20.0/{phone_id}/messages",
                       headers={"Authorization": f"Bearer {token}"},
                       json={"messaging_product": "whatsapp", "to": recipient, "type": "text", "text": {"body": body}},
                       timeout=15)
        if r.status_code >= 300:
            return SendResult("FAILED", error=r.text[:300])
        # Accepted by Meta != delivered. Delivery/read arrive later via signed webhook.
        return SendResult("QUEUED", r.json()["messages"][0]["id"])


def adapter_for(channel: str, cfg):
    if channel == "IN_APP":
        return InAppAdapter(), "LIVE"
    if cfg is None or not cfg.enabled or cfg.mode != "LIVE":
        return SandboxAdapter(channel, cfg.provider if cfg else "sandbox"), "SANDBOX"
    if channel == "EMAIL":
        return SmtpEmailAdapter(cfg), "LIVE"
    if channel == "WHATSAPP":
        return MetaWhatsAppAdapter(cfg), "LIVE"
    return SandboxAdapter(channel, cfg.provider), "SANDBOX"  # SMS provider adapter not yet implemented
