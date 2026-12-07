"""Request metadata helpers that do not trust forwarded headers by default."""

from __future__ import annotations

import ipaddress

from fastapi import Request

from app.core.config import Settings


def client_ip(request: Request, settings: Settings) -> str | None:
    peer = request.client.host if request.client else None
    if not settings.trust_forwarded_headers or not peer:
        return peer
    try:
        trusted = {ipaddress.ip_address(value) for value in settings.trusted_proxy_ips}
        if ipaddress.ip_address(peer) not in trusted:
            return peer
    except ValueError:
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    for candidate in forwarded.split(","):
        value = candidate.strip()
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            continue
    return peer


def request_user_agent(request: Request) -> str | None:
    agent = request.headers.get("user-agent")
    return agent[:255] if agent else None
