"""Email provider interface and initial SMTP/console implementations."""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
import uuid
from dataclasses import dataclass
from email.message import EmailMessage as SMTPMessage
from typing import Protocol

from app.core.config import Settings
from app.core.errors import ConfigurationError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    recipient: str
    subject: str
    text: str
    html: str
    template: str
    message_id: str | None = None


class EmailProvider(Protocol):
    name: str

    async def send(self, message: OutgoingEmail) -> str: ...


class ConsoleEmailProvider:
    """Development provider: records metadata only, never the email body."""

    name = "console"

    async def send(self, message: OutgoingEmail) -> str:
        message_id = message.message_id or f"console-{uuid.uuid4().hex}"
        logger.info(
            "email_console_delivery",
            extra={
                "event": "email_console_delivery",
                "template": message.template,
                "recipient_domain": message.recipient.rsplit("@", 1)[-1],
            },
        )
        return message_id


class SMTPEmailProvider:
    name = "smtp"

    def __init__(self, settings: Settings) -> None:
        if not settings.smtp_host:
            raise ConfigurationError("SMTP_HOST is required for SMTP delivery.")
        self._settings = settings

    async def send(self, message: OutgoingEmail) -> str:
        return await asyncio.to_thread(self._send_sync, message)

    def _send_sync(self, message: OutgoingEmail) -> str:
        settings = self._settings
        email = SMTPMessage()
        email["From"] = f"{settings.email_from_name} <{settings.email_from_address}>"
        email["To"] = message.recipient
        email["Subject"] = message.subject
        if message.message_id:
            # Stable across retries so receiving providers can de-duplicate.
            email["Message-ID"] = message.message_id
        email.set_content(message.text)
        email.add_alternative(message.html, subtype="html")

        if settings.smtp_use_ssl:
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
                context=ssl.create_default_context(),
            )
        else:
            client = smtplib.SMTP(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            )
        try:
            if settings.smtp_use_tls and not settings.smtp_use_ssl:
                client.starttls(context=ssl.create_default_context())
            if settings.smtp_username and settings.smtp_password:
                client.login(
                    settings.smtp_username,
                    settings.smtp_password.get_secret_value(),
                )
            refused = client.send_message(email)
            if refused:
                raise ConfigurationError("The SMTP server refused one or more recipients.")
        finally:
            try:
                client.quit()
            except smtplib.SMTPException:
                client.close()
        return f"smtp-{uuid.uuid4().hex}"


def build_email_provider(settings: Settings) -> EmailProvider:
    if settings.email_transport == "smtp":
        return SMTPEmailProvider(settings)
    return ConsoleEmailProvider()
