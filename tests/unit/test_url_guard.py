"""Exhaustive port of node-microservice/test/urlGuard.test.js, plus new IPv6 cases the
original JS test never actually exercised (present in the source but untested there)."""
import pytest

from app.services.rendering.url_guard import (
    UnsafeRendererUrlError,
    assert_safe_renderer_url,
    is_blocked_request_url,
    is_private_host,
)

ALLOWED = "scisketch-client"


def test_accepts_a_valid_http_renderer_url():
    _, hostname, _ = assert_safe_renderer_url("http://scisketch-client:5173/export-renderer")
    assert hostname == "scisketch-client"


def test_rejects_a_non_http_renderer_url_file_scheme():
    with pytest.raises(UnsafeRendererUrlError):
        assert_safe_renderer_url("file:///etc/passwd")


@pytest.mark.parametrize(
    "host,expected",
    [
        ("169.254.169.254", True),
        ("127.0.0.1", True),
        ("10.0.0.5", True),
        ("192.168.1.10", True),
        ("172.16.9.9", True),
        ("metadata.google.internal", True),
        ("93.184.216.34", False),  # public
    ],
)
def test_flags_cloud_metadata_and_private_ranges_as_private(host, expected):
    assert is_private_host(host) is expected


def test_blocks_requests_to_the_metadata_service():
    assert is_blocked_request_url("http://169.254.169.254/latest/meta-data/", ALLOWED) is True


def test_blocks_file_and_other_non_http_schemes():
    assert is_blocked_request_url("file:///etc/passwd", ALLOWED) is True
    assert is_blocked_request_url("ftp://10.0.0.1/x", ALLOWED) is True


def test_blocks_other_internal_hosts_but_allows_the_trusted_renderer_host():
    assert is_blocked_request_url("http://10.1.2.3:8080/internal", ALLOWED) is True
    assert is_blocked_request_url("http://scisketch-client:5173/export-renderer", ALLOWED) is False


def test_allows_public_asset_hosts_and_data_urls():
    assert is_blocked_request_url("https://files.rcsb.org/view/1abc.pdb", ALLOWED) is False
    assert is_blocked_request_url("data:image/png;base64,AAAA", ALLOWED) is False


@pytest.mark.parametrize(
    "host,expected",
    [
        ("::1", True),  # loopback
        ("fe80::1", True),  # link-local
        ("fd00::1", True),  # unique-local
        ("2001:4860:4860::8888", False),  # public (Google DNS)
    ],
)
def test_ipv6_loopback_and_link_local_blocked(host, expected):
    """Present in the Node source's string-prefix checks but never actually exercised by the
    original urlGuard.test.js — a real coverage gap this migration closes."""
    assert is_private_host(host) is expected
