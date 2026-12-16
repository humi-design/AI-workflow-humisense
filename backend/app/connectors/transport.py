"""SSRF-safe outbound HTTP transport.

Every request is resolved, validated and pinned to a validated destination IP
before the socket is opened. The original hostname is preserved for the Host
header and TLS SNI/certificate verification. Redirects are never followed by
the transport; connectors must validate each redirect target explicitly.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import ssl
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from app.core.errors import BadRequestError

_BLOCKED_HOSTS = {
    "metadata",
    "metadata.google.internal",
    "instance-data",
    "169.254.169.254",
}
_MAX_ADDRESSES = 16


@dataclass(frozen=True, slots=True)
class ValidatedTarget:
    url: str
    scheme: str
    hostname: str
    port: int
    address: str
    host_header: str


async def _resolve(host: str, port: int) -> list[str]:
    def lookup() -> list[str]:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        return list(dict.fromkeys(info[4][0] for info in infos))

    return await asyncio.to_thread(lookup)


def _reject_address(address: str) -> None:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError as exc:
        raise BadRequestError("The destination resolved to an invalid address.") from exc
    if ip == ipaddress.ip_address("169.254.169.254"):
        raise BadRequestError("Cloud metadata endpoints are not allowed.")
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        raise BadRequestError(
            "Private, loopback and link-local destinations require an administrator policy."
        )


async def validate_outbound_url(
    url: str,
    *,
    allow_private: bool = False,
    require_https: bool = True,
) -> ValidatedTarget:
    """Resolve a URL and return a pinned, validated target."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise BadRequestError("Only http and https destinations are supported.")
    if require_https and parsed.scheme != "https":
        raise BadRequestError("HTTPS is required for outbound connector traffic.")
    if parsed.username or parsed.password:
        raise BadRequestError("Credentials must not be embedded in a URL.")
    if not parsed.hostname:
        raise BadRequestError("The destination must include a hostname.")
    hostname = parsed.hostname.rstrip(".").lower()
    if hostname in _BLOCKED_HOSTS:
        raise BadRequestError("The destination host is not allowed.")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addresses = await _resolve(hostname, port)
    except OSError as exc:
        raise BadRequestError("The destination hostname could not be resolved.") from exc
    if not addresses:
        raise BadRequestError("The destination hostname did not resolve.")
    if len(addresses) > _MAX_ADDRESSES:
        raise BadRequestError("The destination resolved to too many addresses.")
    for address in addresses:
        if not allow_private:
            _reject_address(address)
        elif address == "169.254.169.254":
            raise BadRequestError("Cloud metadata endpoints are not allowed.")
    default_port = 443 if parsed.scheme == "https" else 80
    host_header = hostname if port == default_port else f"{hostname}:{port}"
    return ValidatedTarget(
        url=url,
        scheme=parsed.scheme,
        hostname=hostname,
        port=port,
        address=addresses[0],
        host_header=host_header,
    )


class PinnedHTTPTransport(httpx.AsyncHTTPTransport):
    """httpx transport that connects only to a previously validated IP.

    ``Host`` and the ``sni_hostname`` extension keep virtual hosting and TLS
    certificate verification bound to the original hostname.
    """

    def __init__(
        self,
        *,
        allow_private: bool = False,
        require_https: bool = True,
        verify: bool | str | ssl.SSLContext = True,
        **kwargs: object,
    ) -> None:
        if isinstance(verify, str):
            verify = ssl.create_default_context(cafile=verify)
        super().__init__(verify=verify, **kwargs)  # type: ignore[arg-type]
        self._allow_private = allow_private
        self._require_https = require_https

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        target = await validate_outbound_url(
            str(request.url),
            allow_private=self._allow_private,
            require_https=self._require_https,
        )
        pinned_url = request.url.copy_with(host=target.address)
        headers = request.headers.copy()
        headers["Host"] = target.host_header
        extensions = dict(request.extensions)
        extensions["sni_hostname"] = target.hostname
        pinned = httpx.Request(
            method=request.method,
            url=pinned_url,
            headers=headers,
            content=request.content,
            extensions=extensions,
        )
        return await super().handle_async_request(pinned)


def build_http_client(
    *,
    allow_private: bool = False,
    require_https: bool = True,
    timeout: float = 20.0,
    verify: bool | str | ssl.SSLContext = True,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """Build a no-proxy client that validates destinations unless a test transport is supplied."""
    if transport is not None:
        return httpx.AsyncClient(
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
            trust_env=False,
        )
    return httpx.AsyncClient(
        timeout=timeout,
        transport=PinnedHTTPTransport(
            allow_private=allow_private,
            require_https=require_https,
            verify=verify,
            limits=httpx.Limits(max_keepalive_connections=0, max_connections=10),
        ),
        follow_redirects=False,
        trust_env=False,
    )
