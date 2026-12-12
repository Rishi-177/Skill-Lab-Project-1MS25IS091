"""Unit tests for proxy-safe client IP extraction and sliding-window rate limiting."""

from starlette.requests import Request

from app.rate_limit import SlidingWindowRateLimiter, get_client_ip


def _make_request(client_host: str, xff: str | None = None) -> Request:
    headers = []
    if xff is not None:
        headers.append((b"x-forwarded-for", xff.encode("latin-1")))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/extract",
        "headers": headers,
        "client": (client_host, 12345),
    }
    return Request(scope)


def test_direct_mode_ignores_spoofed_xff():
    req = _make_request("203.0.113.5", xff="1.2.3.4, 5.6.7.8")
    assert get_client_ip(req, trust_proxy_hops=0) == "203.0.113.5"


def test_render_proxy_uses_rightmost_hop_not_spoofed_leftmost():
    # Attacker sends X-Forwarded-For: 9.9.9.9, Render appends real client IP 198.51.100.42
    req = _make_request("10.0.0.15", xff="9.9.9.9, 198.51.100.42")
    assert get_client_ip(req, trust_proxy_hops=1) == "198.51.100.42"


def test_invalid_xff_falls_back_to_socket_ip():
    req = _make_request("10.0.0.15", xff="not-an-ip")
    assert get_client_ip(req, trust_proxy_hops=1) == "10.0.0.15"


def test_sliding_window_rate_limiter():
    now = [100.0]
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60, clock=lambda: now[0])

    assert limiter.check("198.51.100.42")[0] is True
    assert limiter.check("198.51.100.42")[0] is True
    allowed, retry_after = limiter.check("198.51.100.42")
    assert allowed is False
    assert retry_after is not None and retry_after >= 1

    # Different IP unaffected
    assert limiter.check("198.51.100.99")[0] is True

    # Window expires
    now[0] = 161.0
    assert limiter.check("198.51.100.42")[0] is True
