"""URL normalisation, approved-domain checks and SSRF protection.

Every outbound request made by the pipeline must pass :func:`validate_outbound_url`.
It rejects non-HTTPS schemes, embedded credentials, unexpected ports, hosts outside
the approved-domain list and any host that resolves to a non-public address
(loopback, private, link-local, reserved, multicast, cloud metadata).

Known limitation (documented in docs/KNOWN_LIMITATIONS.md): resolution happens
before the connection, so DNS rebinding remains possible until Phase 1.3 pins the
validated IP inside the HTTP transport.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Collection
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

Resolver = Callable[[str], list[str]]

_DEFAULT_PORTS = {"http": 80, "https": 443}
_TRACKING_PREFIXES = ("utm_",)
_TRACKING_KEYS = frozenset({"fbclid", "gclid", "mc_cid", "mc_eid"})


class UrlPolicyError(ValueError):
    """Raised when a URL is not allowed. ``code`` is stable for audit logs."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def normalize_url(url: str) -> str:
    """Canonical form used for de-duplication and unique constraints.

    Lower-cases scheme and host, drops default ports, fragments and common
    tracking parameters, and guarantees a non-empty path.
    """
    parts = urlsplit(url.strip())
    if not parts.scheme or not parts.hostname:
        raise UrlPolicyError("invalid_url", "URL must include a scheme and host")
    scheme = parts.scheme.lower()
    host = parts.hostname.lower().rstrip(".")
    port = parts.port
    netloc = host if port is None or port == _DEFAULT_PORTS.get(scheme) else f"{host}:{port}"
    if parts.username or parts.password:
        # Keep credentials visible to validation (which rejects them) but never normalise
        # them away silently.
        raise UrlPolicyError("credentials_in_url", "URLs must not embed credentials")
    query = urlencode(
        [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not k.lower().startswith(_TRACKING_PREFIXES) and k.lower() not in _TRACKING_KEYS
        ]
    )
    return urlunsplit((scheme, netloc, parts.path or "/", query, ""))


def default_resolver(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({str(info[4][0]) for info in infos})


def is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def host_in_domains(host: str, domains: Collection[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in (d.lower().strip(".") for d in domains))


@dataclass(frozen=True, slots=True)
class ValidatedUrl:
    url: str
    host: str
    addresses: tuple[str, ...]


def validate_outbound_url(
    url: str,
    *,
    approved_domains: Collection[str] | None,
    allowed_schemes: Collection[str] = ("https",),
    allowed_ports: Collection[int] = (443,),
    resolver: Resolver = default_resolver,
) -> ValidatedUrl:
    """Validate a URL for an outbound request. ``approved_domains=None`` means any public host
    (used only for link checks of registry entries, never for content acquisition)."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in allowed_schemes:
        raise UrlPolicyError("scheme_not_allowed", f"scheme '{scheme}' is not allowed")
    if parts.username or parts.password:
        raise UrlPolicyError("credentials_in_url", "URLs must not embed credentials")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise UrlPolicyError("invalid_url", "URL has no host")
    try:
        port = parts.port or _DEFAULT_PORTS[scheme]
    except ValueError as exc:
        raise UrlPolicyError("invalid_port", "URL port is invalid") from exc
    if port not in allowed_ports:
        raise UrlPolicyError("port_not_allowed", f"port {port} is not allowed")
    if approved_domains is not None and not host_in_domains(host, approved_domains):
        raise UrlPolicyError("domain_not_approved", f"host '{host}' is not an approved domain")

    try:
        literal = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        literal = None
    if literal is not None:
        addresses = [str(literal)]
    else:
        try:
            addresses = resolver(host)
        except OSError as exc:
            raise UrlPolicyError("dns_failure", f"could not resolve '{host}'") from exc
    if not addresses:
        raise UrlPolicyError("dns_failure", f"'{host}' resolved to no addresses")
    blocked = [a for a in addresses if not is_public_ip(a)]
    if blocked:
        raise UrlPolicyError("non_public_address", f"'{host}' resolves to a non-public address")
    return ValidatedUrl(url=url, host=host, addresses=tuple(addresses))
