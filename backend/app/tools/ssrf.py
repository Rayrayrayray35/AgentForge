from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Iterable
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler

from app.tools.errors import SSRFError

Resolver = Callable[[str], list[str]]

_ALLOWED_PORTS = {None, 443}
_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
}
_BLOCKED_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".lan",
    ".home.arpa",
)
_CGNAT = ipaddress.ip_network("100.64.0.0/10")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _domain_matches(host: str, pattern: str) -> bool:
    host = host.strip().lower().rstrip(".")
    pattern = pattern.strip().lower().rstrip(".")
    pattern = pattern.removeprefix("*.")
    if not host or not pattern:
        return False
    return host == pattern or host.endswith("." + pattern)


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return _is_public_ip(ip.ipv4_mapped)
        if ip.sixtofour is not None:
            return _is_public_ip(ip.sixtofour)
        if ip.teredo is not None:
            return _is_public_ip(ip.teredo[0]) and _is_public_ip(ip.teredo[1])
        if ip.scope_id:
            return False
    if isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT:
        return False
    return bool(
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def _default_resolver(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise SSRFError(f"DNS resolution failed for {host}: {exc}") from exc
    addresses: list[str] = []
    for info in infos:
        address = info[4][0]
        if address not in addresses:
            addresses.append(address)
    return addresses


def _looks_like_numeric_host(host: str) -> bool:
    labels = host.split(".")
    if not labels:
        return False
    for label in labels:
        if label.isdigit():
            continue
        if label.startswith("0x") and len(label) > 2:
            try:
                int(label, 16)
            except ValueError:
                return False
            continue
        return False
    return True


def _check_hostname_policy(
    host: str,
    *,
    allowed_domains: Iterable[str] | None,
    blocked_domains: Iterable[str] | None,
) -> None:
    if host in _BLOCKED_HOSTNAMES or any(host.endswith(suffix) for suffix in _BLOCKED_SUFFIXES):
        raise SSRFError(f"hostname is not allowed: {host}")
    for pattern in blocked_domains or ():
        if _domain_matches(host, pattern):
            raise SSRFError(f"domain is blocked: {pattern}")
    allowed = [item for item in (allowed_domains or ()) if item and item.strip()]
    if allowed and not any(_domain_matches(host, pattern) for pattern in allowed):
        raise SSRFError(f"domain is not in the allowlist: {host}")


def validate_link(
    url: str,
    *,
    allowed_domains: Iterable[str] | None = None,
    blocked_domains: Iterable[str] | None = None,
) -> str:
    """Validate syntax and host policy only. Never use this alone for network I/O."""
    if not isinstance(url, str):
        raise SSRFError("URL must be a string")
    if not url or not url.strip():
        raise SSRFError("URL is required")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F or ch.isspace() for ch in url):
        raise SSRFError("URL contains whitespace or control characters")
    candidate = url

    try:
        parsed = urlsplit(candidate)
    except ValueError as exc:
        raise SSRFError(f"invalid URL: {exc}") from exc
    if parsed.scheme.lower() != "https":
        raise SSRFError("only https URLs are allowed")
    if parsed.username is not None or parsed.password is not None:
        raise SSRFError("URL userinfo is not allowed")
    try:
        port = parsed.port
    except ValueError as exc:
        raise SSRFError(f"invalid URL port: {exc}") from exc
    if port not in _ALLOWED_PORTS:
        raise SSRFError("only port 443 is allowed")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise SSRFError("URL hostname is required")
    if "%" in host:
        raise SSRFError("URL hostname zone identifiers are not allowed")

    _check_hostname_policy(
        host,
        allowed_domains=allowed_domains,
        blocked_domains=blocked_domains,
    )

    literal: ipaddress.IPv4Address | ipaddress.IPv6Address | None
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _is_public_ip(literal):
            raise SSRFError(f"IP address is not public: {host}")
        return candidate
    if _looks_like_numeric_host(host):
        raise SSRFError(f"ambiguous numeric hostname: {host}")

    return candidate


def validate_url(
    url: str,
    *,
    allowed_domains: Iterable[str] | None = None,
    blocked_domains: Iterable[str] | None = None,
    resolver: Resolver | None = None,
) -> str:
    """Validate a URL for outbound network access.

    Only HTTPS on port 443 is accepted. Hostnames that are, or resolve to,
    private, loopback, link-local, CGNAT, multicast or reserved addresses are
    rejected. Every resolved address is checked so DNS pinning tricks with
    mixed public/private answers fail closed.
    """

    candidate = validate_link(url, allowed_domains=allowed_domains, blocked_domains=blocked_domains)
    host = urlsplit(candidate).hostname.lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return candidate
    resolve = resolver or _default_resolver
    try:
        addresses = resolve(host)
    except SSRFError:
        raise
    except OSError as exc:
        raise SSRFError(f"DNS resolution failed for {host}: {exc}") from exc
    if not addresses:
        raise SSRFError(f"DNS resolution returned no addresses for {host}")
    for address in addresses:
        try:
            ip = ipaddress.ip_address(str(address).strip().strip("[]"))
        except ValueError as exc:
            raise SSRFError(f"resolver returned an invalid address for {host}") from exc
        if not _is_public_ip(ip):
            raise SSRFError(f"hostname resolves to a non-public address: {host}")

    return candidate


def validate_redirect(
    url: str,
    *,
    allowed_domains: Iterable[str] | None = None,
    blocked_domains: Iterable[str] | None = None,
    resolver: Resolver | None = None,
) -> str:
    """Re-validate every redirect target with the same policy."""

    return validate_url(
        url,
        allowed_domains=allowed_domains,
        blocked_domains=blocked_domains,
        resolver=resolver,
    )


class SSRFGuard:
    """Configurable wrapper around :func:`validate_url`."""

    def __init__(
        self,
        *,
        resolver: Resolver | None = None,
        allowed_domains: Iterable[str] | None = None,
        blocked_domains: Iterable[str] | None = None,
    ) -> None:
        self.resolver = resolver
        self.allowed_domains = list(allowed_domains) if allowed_domains is not None else None
        self.blocked_domains = list(blocked_domains) if blocked_domains is not None else None

    def validate_url(
        self,
        url: str,
        *,
        allowed_domains: Iterable[str] | None = None,
        blocked_domains: Iterable[str] | None = None,
    ) -> str:
        return validate_url(
            url,
            allowed_domains=self.allowed_domains if allowed_domains is None else allowed_domains,
            blocked_domains=self.blocked_domains if blocked_domains is None else blocked_domains,
            resolver=self.resolver,
        )

    def validate_redirect(self, url: str, **kwargs: object) -> str:
        return self.validate_url(url, **kwargs)
