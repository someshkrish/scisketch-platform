"""SSRF guards for the headless Chromium export renderer.

Direct port of node-microservice/src/utils/urlGuard.js. See that file's original docstring
for the full threat model: the export worker points Playwright at a configured client URL and
loads user-controlled scene graph data, so (1) a tampered renderer URL could aim the browser
at an internal service or the cloud metadata endpoint, and (2) user data could trigger
sub-requests to internal IPs or read local files via file://.

Ported verbatim rather than "improved" — this is exactly the kind of small, pure, easy-to-
exhaustively-test module the migration plan calls out as low-risk to port early (Phase B1),
and it is the closest thing to a security boundary in the whole rendering pipeline.
"""
from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

ALLOWED_SCHEMES = {"http", "https"}


class UnsafeRendererUrlError(ValueError):
    pass


def assert_safe_renderer_url(renderer_url: str) -> tuple[str, str, str]:
    """Parses the configured renderer URL, returns (origin, hostname, port), raising if unusable."""
    parsed = urlparse(renderer_url)
    if not parsed.scheme or not parsed.netloc:
        raise UnsafeRendererUrlError(f"Invalid renderer URL: {renderer_url}")
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise UnsafeRendererUrlError(f"Renderer URL must be http(s): got {parsed.scheme}:")
    origin = f"{parsed.scheme}://{parsed.netloc}"
    hostname = (parsed.hostname or "").lower()
    port = str(parsed.port) if parsed.port else ""
    return origin, hostname, port


def is_private_host(hostname: str) -> bool:
    """True for IPs/hostnames that point at internal infrastructure and must never be fetched."""
    host = hostname.lower().strip("[]")

    if host in ("169.254.169.254", "metadata.google.internal"):
        return True
    if host == "::1" or host.startswith("fc") or host.startswith("fd") or host.startswith("fe80"):
        return True

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        if ip.version == 6:
            # Covers ::1, fc00::/7 (unique-local), fe80::/10 (link-local) beyond the string
            # prefix checks above, plus any other reserved/private IPv6 range.
            return ip.is_loopback or ip.is_private or ip.is_link_local
        # IPv4
        return ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified

    return host == "localhost"


def is_blocked_request_url(request_url: str, allowed_host: str | None, allowed_file_prefix: str | None = None) -> bool:
    """Decides whether an outgoing browser request should be aborted.

    `allowed_host` is the renderer hostname that is always permitted (it is legitimately
    internal in Docker). `allowed_file_prefix` is a file:// directory prefix the lean renderer page may
    load its own files from; every other file:// URL stays blocked.
    """
    parsed = urlparse(request_url)
    if not parsed.scheme:
        return True  # unparseable-as-schemed → block

    if parsed.scheme in ("data", "blob", "about"):
        return False  # in-page resources that never hit the network

    if parsed.scheme == "file":
        return not (allowed_file_prefix and request_url.startswith(allowed_file_prefix))

    if parsed.scheme not in ALLOWED_SCHEMES:
        return True  # blocks chrome://, ftp://, etc.

    host = (parsed.hostname or "").lower()
    if allowed_host and host == allowed_host.lower():
        return False  # the configured renderer host is explicitly trusted

    return is_private_host(host)
