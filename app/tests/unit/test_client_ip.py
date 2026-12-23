"""Unit tests for trusted-proxy client IP resolution."""

from __future__ import annotations

from starlette.requests import Request

from app.core.security.client_ip import resolve_client_ip


def _request(
    peer: str,
    headers: list[tuple[str, str]] | None = None,
) -> Request:
    raw_headers = [
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in (headers or [])
    ]
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/auth/login",
            "headers": raw_headers,
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": (peer, 12345),
        }
    )


class TestResolveClientIp:
    def test_untrusted_peer_ignores_forwarded_header(self):
        request = _request("198.51.100.10", [("x-forwarded-for", "203.0.113.9")])
        assert resolve_client_ip(request) == "198.51.100.10"

    def test_untrusted_peer_ignores_header_when_other_proxies_configured(self):
        request = _request("198.51.100.10", [("x-forwarded-for", "203.0.113.9")])
        assert (
            resolve_client_ip(request, trusted_proxies=["10.0.0.0/8"])
            == "198.51.100.10"
        )

    def test_trusted_proxy_honors_forwarded_client(self):
        request = _request("10.0.0.5", [("x-forwarded-for", "203.0.113.9")])
        assert (
            resolve_client_ip(request, trusted_proxies=["10.0.0.0/8"])
            == "203.0.113.9"
        )

    def test_trusted_proxy_walks_chain_from_right_to_left(self):
        request = _request(
            "10.0.0.2",
            [("x-forwarded-for", "198.51.100.99, 203.0.113.9, 10.0.0.1")],
        )
        # The leftmost spoofed prefix must be ignored; the rightmost untrusted
        # hop appended by our trusted proxy is the real client address.
        assert (
            resolve_client_ip(request, trusted_proxies=["10.0.0.0/8"])
            == "203.0.113.9"
        )

    def test_all_trusted_chain_returns_first_hop(self):
        request = _request(
            "10.0.0.2",
            [("x-forwarded-for", "10.0.0.9, 10.0.0.1")],
        )
        assert (
            resolve_client_ip(request, trusted_proxies=["10.0.0.0/8"])
            == "10.0.0.9"
        )

    def test_multiple_forwarded_headers_are_combined(self):
        request = _request(
            "10.0.0.2",
            [
                ("x-forwarded-for", "203.0.113.9"),
                ("x-forwarded-for", "10.0.0.1"),
            ],
        )
        assert (
            resolve_client_ip(request, trusted_proxies=["10.0.0.0/8"])
            == "203.0.113.9"
        )

    def test_missing_forwarded_header_returns_peer(self):
        request = _request("10.0.0.5")
        assert resolve_client_ip(request, trusted_proxies=["10.0.0.0/8"]) == "10.0.0.5"

    def test_malformed_forwarded_entry_falls_back_to_peer(self):
        request = _request("10.0.0.5", [("x-forwarded-for", "not-an-ip")])
        assert resolve_client_ip(request, trusted_proxies=["10.0.0.0/8"]) == "10.0.0.5"

    def test_ports_and_ipv4_mapped_addresses_are_normalized(self):
        request = _request(
            "10.0.0.5",
            [("x-forwarded-for", "203.0.113.7:8443")],
        )
        assert (
            resolve_client_ip(request, trusted_proxies=["10.0.0.0/8"])
            == "203.0.113.7"
        )

        mapped = _request("::ffff:10.0.0.5", [("x-forwarded-for", "[2001:db8::7]:443")])
        assert (
            resolve_client_ip(mapped, trusted_proxies=["10.0.0.0/8"])
            == "2001:db8::7"
        )

    def test_ipv6_trusted_proxy_network(self):
        request = _request("2001:db8::5", [("x-forwarded-for", "2001:db8:1::9")])
        assert (
            resolve_client_ip(request, trusted_proxies=["2001:db8::/32"])
            == "2001:db8:1::9"
        )

    def test_invalid_trusted_proxy_entries_are_ignored(self):
        request = _request("10.0.0.5", [("x-forwarded-for", "203.0.113.9")])
        assert resolve_client_ip(request, trusted_proxies=["not-a-cidr"]) == "10.0.0.5"
