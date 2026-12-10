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
import re
import socket
from collections.abc import Callable, Collection
from dataclasses import dataclass
from urllib.parse import unquote_plus, urlsplit, urlunsplit

Resolver = Callable[[str], list[str]]

_DEFAULT_PORTS = {"http": 80, "https": 443}
_TRACKING_PREFIXES = ("utm_",)
# Parameters that only identify a click or campaign; removing them never
# changes which document a URL points to.
_TRACKING_KEYS = frozenset(
    {
        "fbclid",
        "gclid",
        "gclsrc",
        "dclid",
        "msclkid",
        "yclid",
        "igshid",
        "mc_cid",
        "mc_eid",
        "_ga",
        "_gl",
        "mkt_tok",
    }
)
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_PERCENT_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")


def _normalize_escapes(component: str) -> str:
    """Decode escapes of unreserved characters and upper-case the rest (RFC 3986 6.2.2)."""

    def fix(match: re.Match[str]) -> str:
        char = chr(int(match.group(1), 16))
        return char if char in _UNRESERVED else "%" + match.group(1).upper()

    return _PERCENT_ESCAPE.sub(fix, component)


def _remove_dot_segments(path: str) -> str:
    """RFC 3986 5.2.4: resolve '.' and '..' without touching other segments."""
    output: list[str] = []
    segments = path.split("/")
    for index, segment in enumerate(segments):
        if segment == ".":
            if index == len(segments) - 1:
                output.append("")
            continue
        if segment == "..":
            if len(output) > 1:
                output.pop()
            if index == len(segments) - 1:
                output.append("")
            continue
        output.append(segment)
    result = "/".join(output)
    return result if result.startswith("/") else "/" + result


def _ascii_host(host: str) -> str:
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise UrlPolicyError("invalid_host", "URL host is not a valid domain name") from exc


class UrlPolicyError(ValueError):
    """Raised when a URL is not allowed. ``code`` is stable for audit logs."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def normalize_url(url: str) -> str:
    """Canonical form used for de-duplication and unique constraints.

    Lower-cases scheme and host (IDNA-encoded), drops default ports, fragments
    and click-tracking parameters, resolves dot segments, normalises percent
    escapes, sorts query parameters by name (stable for repeated names) and
    guarantees a non-empty path. Path case and trailing slashes are kept:
    servers may treat them as different documents.
    """
    raw = url.strip()
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw):
        raise UrlPolicyError("invalid_url", "URL contains control characters")
    parts = urlsplit(raw)
    if not parts.scheme or not parts.hostname:
        raise UrlPolicyError("invalid_url", "URL must include a scheme and host")
    if parts.username or parts.password:
        # Keep credentials visible to validation (which rejects them) but never normalise
        # them away silently.
        raise UrlPolicyError("credentials_in_url", "URLs must not embed credentials")
    scheme = parts.scheme.lower()
    host = parts.hostname.lower().rstrip(".")
    # IPv6 literals are already ASCII and need their brackets back.
    host = _ascii_host(host) if ":" not in host else f"[{host}]"
    try:
        port = parts.port
    except ValueError as exc:
        raise UrlPolicyError("invalid_port", "URL port is invalid") from exc
    netloc = host if port is None or port == _DEFAULT_PORTS.get(scheme) else f"{host}:{port}"
    # Query pairs stay in their raw (escaped) form: decoding and re-encoding
    # would change URLs whose escapes are not valid UTF-8.
    kept: list[tuple[str, str]] = []
    for raw_pair in parts.query.split("&"):
        if not raw_pair:
            continue
        raw_key = raw_pair.split("=", 1)[0]
        key = unquote_plus(raw_key).lower()
        if key.startswith(_TRACKING_PREFIXES) or key in _TRACKING_KEYS:
            continue
        kept.append((raw_key, _normalize_escapes(raw_pair)))
    query = "&".join(pair for _key, pair in sorted(kept, key=lambda item: item[0]))
    path = _remove_dot_segments(_normalize_escapes(parts.path or "/"))
    return urlunsplit((scheme, netloc, path, query, ""))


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
