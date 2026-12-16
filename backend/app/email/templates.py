"""Small, dependency-free transactional email templates."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from urllib.parse import quote

from app.core.config import Settings


@dataclass(frozen=True, slots=True)
class RenderedEmail:
    subject: str
    text: str
    html: str


def _link(settings: Settings, path: str, token: str | None = None) -> str:
    base = settings.frontend_url.rstrip("/")
    if token:
        return f"{base}{path}?token={quote(token, safe='')}"
    return f"{base}{path}"


def _layout(
    title: str,
    body: str,
    action: str | None = None,
    url: str | None = None,
    brand: dict[str, str] | None = None,
) -> str:
    brand = brand or {}
    color = brand.get("primary_color") or "#111111"
    name = brand.get("name") or "Humisense Brain"
    logo = brand.get("logo_url")
    logo_html = (
        f'<p><img src="{escape(logo, quote=True)}" alt="{escape(name)}" '
        'style="max-height:40px;max-width:220px"></p>'
        if logo
        else ""
    )
    button = (
        f'<p><a href="{escape(url, quote=True)}" '
        f'style="display:inline-block;padding:10px 16px;'
        f'background:{escape(color, quote=True)};color:#fff;text-decoration:none">'
        f"{escape(action or 'Open Humisense')}</a></p>"
        if url
        else ""
    )
    return (
        '<div style="font-family:Arial,sans-serif;line-height:1.5;color:#222">'
        f"{logo_html}<h2>{escape(title)}</h2><p>{body}</p>{button}"
        f'<p style="color:#777;font-size:12px">{escape(name)} security notice</p></div>'
    )


def render_email(
    template: str,
    context: dict[str, str],
    settings: Settings,
    *,
    brand: dict[str, str] | None = None,
) -> RenderedEmail:
    name = context.get("full_name") or "there"
    organization = context.get("organization_name") or "your organization"
    token = context.get("token")

    if template == "verify_email":
        url = _link(settings, "/verify-email", token)
        subject = "Verify your Humisense email address"
        text = (
            f"Hello {name},\n\nVerify your email for {organization}:\n{url}\n\n"
            "This link expires and can be used once."
        )
        html = _layout(
            "Verify your email",
            f"Hello {escape(name)}, verify your email for {escape(organization)}.",
            "Verify email",
            url,
            brand,
        )
    elif template == "password_reset":
        url = _link(settings, "/reset-password", token)
        subject = "Reset your Humisense password"
        text = (
            f"Hello {name},\n\nReset your password:\n{url}\n\n"
            "If you did not request this, you can ignore this message. "
            "The link expires and can be used once."
        )
        html = _layout(
            "Reset your password",
            "Use the button below to choose a new password.",
            "Reset password",
            url,
            brand,
        )
    elif template == "invitation":
        url = _link(settings, "/accept-invitation", token)
        subject = f"Invitation to {organization} on Humisense"
        text = (
            f"Hello,\n\nYou were invited to join {organization} on Humisense Brain:\n{url}\n\n"
            "This invitation expires and can be used once."
        )
        html = _layout(
            "You are invited",
            f"Join {escape(organization)} on Humisense Brain.",
            "Accept invitation",
            url,
            brand,
        )
    elif template == "invitation_accepted":
        subject = f"{name} joined {organization}"
        text = f"{name} accepted the invitation to join {organization}."
        html = _layout("Invitation accepted", escape(text), brand=brand)
    elif template == "security_alert":
        event_type = context.get("event_type", "security event")
        subject = f"Security alert for {organization}"
        text = (
            f"A {event_type} was recorded for {organization}. "
            "Review the security events in Humisense."
        )
        html = _layout("Security alert", escape(text), brand=brand)
    elif template == "mfa_enabled":
        subject = "Multi-factor authentication enabled"
        text = (
            "MFA was enabled for your Humisense account. "
            "If this was not you, contact your administrator immediately."
        )
        html = _layout("MFA enabled", escape(text), brand=brand)
    elif template == "mfa_disabled":
        subject = "Multi-factor authentication disabled"
        text = (
            "MFA was disabled for your Humisense account. "
            "If this was not you, contact your administrator immediately."
        )
        html = _layout("MFA disabled", escape(text), brand=brand)
    elif template == "workforce_message":
        subject = context.get("subject") or f"Message from {organization}"
        text = context.get("body") or ""
        html = _layout(
            subject,
            escape(text).replace("\n", "<br>"),
            brand=brand,
        )
    else:
        raise ValueError(f"Unknown email template: {template}")
    return RenderedEmail(subject=subject, text=text, html=html)
