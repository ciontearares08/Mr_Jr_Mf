"""Unit tests for scripts/benchmark_nfr01.py."""

from __future__ import annotations

import http.client
import importlib.util
import json
import ssl
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[3] / "scripts" / "benchmark_nfr01.py"
SPEC = importlib.util.spec_from_file_location("benchmark_nfr01", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
bench = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = bench
SPEC.loader.exec_module(bench)


def test_percentile_and_compute_stats() -> None:
    values = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert bench.percentile(values, 0.0) == 10.0
    assert bench.percentile(values, 50.0) == 30.0
    assert bench.percentile(values, 95.0) == pytest.approx(48.0)
    assert bench.percentile(values, 100.0) == 50.0
    assert bench.percentile([42.0], 95.0) == 42.0

    stats = bench.compute_stats([50.0, 10.0, 30.0, 20.0, 40.0], errors=1)
    assert stats.count == 5
    assert stats.errors == 1
    assert stats.min_ms == 10.0
    assert stats.p50_ms == 30.0
    assert stats.p95_ms == pytest.approx(48.0)
    assert stats.p99_ms == pytest.approx(49.6)
    assert stats.max_ms == 50.0
    assert stats.mean_ms == 30.0

    with pytest.raises(ValueError):
        bench.percentile([], 50.0)
    with pytest.raises(ValueError):
        bench.percentile([1.0], 101.0)


def test_health_probe_path() -> None:
    assert bench.health_probe_path("http://localhost:8000") == "/api/health"
    assert bench.health_probe_path("https://agri-api.example.run.app") == "/api/health"
    assert bench.health_probe_path("https://agri-api.example.run.app/api") == "/health"
    assert bench.health_probe_path("https://agri-api.example.run.app/api/") == "/health"


def _make_fake_request(
    *,
    require_api_prefix: bool = False,
    cold_ms: float = 4500.0,
    first_ms: float = 1200.0,
    warm_ms: float = 85.0,
    fail_path: str | None = None,
    fail_first_only_path: str | None = None,
) -> Any:
    """Build a fake HttpSession.request method for offline testing."""
    seen_endpoints: set[str] = set()

    def fake_request(
        self: Any,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        retry_on_disconnect: bool = True,
    ) -> Any:
        full_path = f"{self.base_path}{path}" if path.startswith("/") else path

        if method == "GET" and full_path == "/api/health":
            return bench.HttpResponse(
                status=200,
                headers={"content-type": "application/json"},
                body=b'{"status":"ok"}',
                elapsed_ms=cold_ms,
            )

        if method == "POST" and path == "/auth/token":
            if require_api_prefix and self.base_path != "/api":
                return bench.HttpResponse(
                    status=405,
                    headers={},
                    body=b"Method Not Allowed",
                    elapsed_ms=15.0,
                )
            return bench.HttpResponse(
                status=200,
                headers={"content-type": "application/json"},
                body=b'{"access_token":"tok-123","token_type":"bearer"}',
                elapsed_ms=40.0,
            )

        if method == "GET" and path == "/fields":
            return bench.HttpResponse(
                status=200,
                headers={"content-type": "application/json"},
                body=json.dumps(
                    [
                        {"id": 2, "name": "Flakkebjerg winter wheat"},
                        {"id": 1, "name": "Amager winter wheat"},
                    ]
                ).encode("utf-8"),
                elapsed_ms=30.0,
            )

        if fail_path and path == fail_path:
            return bench.HttpResponse(
                status=500,
                headers={},
                body=b"Internal Server Error",
                elapsed_ms=warm_ms,
            )

        if path not in seen_endpoints:
            seen_endpoints.add(path)
            if fail_first_only_path and path == fail_first_only_path:
                return bench.HttpResponse(
                    status=500,
                    headers={},
                    body=b"Priming failed",
                    elapsed_ms=first_ms,
                )
            elapsed = first_ms
        else:
            elapsed = warm_ms

        return bench.HttpResponse(
            status=200,
            headers={"content-type": "application/json"},
            body=b"{}",
            elapsed_ms=elapsed,
        )

    return fake_request


def test_run_benchmark_passes_and_separates_cold_start(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bench.HttpSession, "connect", lambda self: None)
    monkeypatch.setattr(
        bench.HttpSession,
        "request",
        _make_fake_request(
            require_api_prefix=True,
            cold_ms=6200.0,  # exceeds 2000 ms, but cold start is separate
            first_ms=2500.0,  # priming request is separate from warm distribution
            warm_ms=95.0,
        ),
    )

    json_out = tmp_path / "out.json"
    md_out = tmp_path / "out.md"
    exit_code = bench.main(
        [
            "https://agri-api.example.run.app",
            "--email",
            "presenter@example.com",
            "--password",
            "secret-password",
            "--all-fields",
            "--requests",
            "5",
            "--concurrent-requests",
            "4",
            "--concurrency",
            "2",
            "--threshold-ms",
            "2000",
            "--json-out",
            str(json_out),
            "--markdown-out",
            str(md_out),
        ]
    )

    assert exit_code == 0
    stdout = capsys.readouterr().out
    assert "# NFR-01 Latency Benchmark (PASS)" in stdout
    assert "6200.0 ms" in stdout

    data = json.loads(json_out.read_text(encoding="utf-8"))
    assert data["passed"] is True
    assert data["api_base_url"] == "https://agri-api.example.run.app/api"
    assert data["cold_probe_ms"] == 6200.0
    assert [f["field_id"] for f in data["fields"]] == [1, 2]
    for field in data["fields"]:
        assert len(field["endpoints"]) == 4
        for ep in field["endpoints"]:
            assert ep["first_ms"] == 2500.0
            assert ep["sequential"]["p95_ms"] == 95.0
            assert ep["concurrent"]["p95_ms"] == 95.0
            assert ep["passed"] is True

    assert md_out.read_text(encoding="utf-8") == stdout


def test_run_benchmark_fails_when_warm_p95_exceeds_threshold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bench.HttpSession, "connect", lambda self: None)
    monkeypatch.setattr(
        bench.HttpSession,
        "request",
        _make_fake_request(cold_ms=100.0, first_ms=100.0, warm_ms=2500.0),
    )

    exit_code = bench.main(
        [
            "http://localhost:8000",
            "--email",
            "presenter@example.com",
            "--password",
            "secret-password",
            "--requests",
            "3",
            "--concurrent-requests",
            "0",
            "--threshold-ms",
            "2000",
            "--format",
            "json",
        ]
    )
    assert exit_code == 1


def test_run_benchmark_fails_on_http_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bench.HttpSession, "connect", lambda self: None)
    monkeypatch.setattr(
        bench.HttpSession,
        "request",
        _make_fake_request(
            cold_ms=100.0,
            first_ms=100.0,
            warm_ms=50.0,
            fail_path="/fields/1/satellite",
        ),
    )

    exit_code = bench.main(
        [
            "http://localhost:8000",
            "--email",
            "presenter@example.com",
            "--password",
            "secret-password",
            "--field-id",
            "1",
            "--requests",
            "3",
            "--concurrent-requests",
            "0",
        ]
    )
    assert exit_code == 1


def test_run_benchmark_fails_when_priming_request_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bench.HttpSession, "connect", lambda self: None)
    monkeypatch.setattr(
        bench.HttpSession,
        "request",
        _make_fake_request(
            cold_ms=100.0,
            first_ms=100.0,
            warm_ms=50.0,
            fail_first_only_path="/fields/1/overview",
        ),
    )

    exit_code = bench.main(
        [
            "http://localhost:8000",
            "--email",
            "presenter@example.com",
            "--password",
            "secret-password",
            "--field-id",
            "1",
            "--requests",
            "3",
            "--concurrent-requests",
            "0",
            "--format",
            "json",
        ]
    )
    assert exit_code == 1


def test_probe_cold_start_redirect_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_redirect(self: Any, method: str, path: str, **kwargs: Any) -> Any:
        return bench.HttpResponse(
            status=302,
            headers={"location": "https://agri-api.example.run.app/api/health"},
            body=b"",
            elapsed_ms=20.0,
        )

    monkeypatch.setattr(bench.HttpSession, "request", fake_redirect)
    with pytest.raises(bench.BenchmarkError, match=r"try using https://"):
        bench.probe_cold_start("http://agri-api.example.run.app")


def test_discover_fields_malformed_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        bench.HttpSession,
        "request",
        lambda self, *a, **kw: bench.HttpResponse(
            status=200, headers={}, body=b"not-json", elapsed_ms=10.0
        ),
    )
    with pytest.raises(bench.BenchmarkError, match="non-JSON"):
        bench.discover_fields("http://localhost:8000", "tok", None, False)

    monkeypatch.setattr(
        bench.HttpSession,
        "request",
        lambda self, *a, **kw: bench.HttpResponse(
            status=200, headers={}, body=b'[{"name":"missing id"}]', elapsed_ms=10.0
        ),
    )
    with pytest.raises(bench.BenchmarkError, match="malformed field entry"):
        bench.discover_fields("http://localhost:8000", "tok", None, False)


class _FakeResponse:
    def __init__(
        self,
        status: int = 200,
        headers: list[tuple[str, str]] | None = None,
        body: bytes = b"{}",
    ) -> None:
        self.status = status
        self._headers = headers or []
        self._body = body

    def read(self) -> bytes:
        return self._body

    def getheaders(self) -> list[tuple[str, str]]:
        return self._headers


def test_http_session_keepalive_retry_close_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[Any] = []
    outcomes: list[Any] = [
        _FakeResponse(200, [("Connection", "keep-alive")], b'{"n":1}'),
        _FakeResponse(200, [("Connection", "close")], b'{"n":2}'),
        http.client.RemoteDisconnected("stale"),
        _FakeResponse(200, [], b'{"n":3}'),
        TimeoutError("timed out"),
        ssl.SSLError("tls failure"),
    ]

    class FakeHTTPConnection:
        def __init__(self, host: str, port: int, timeout: float = 30.0) -> None:
            self.host = host
            self.port = port
            self.timeout = timeout
            self.sock: object | None = None
            self.connect_calls = 0
            self.closed = False
            created.append(self)

        def connect(self) -> None:
            self.connect_calls += 1
            self.sock = object()

        def request(
            self,
            method: str,
            url: str,
            body: bytes | None = None,
            headers: dict[str, str] | None = None,
        ) -> None:
            if self.sock is None:
                self.connect()

        def getresponse(self) -> _FakeResponse:
            nxt = outcomes.pop(0)
            if isinstance(nxt, BaseException):
                raise nxt
            return nxt

        def close(self) -> None:
            self.closed = True
            self.sock = None

    monkeypatch.setattr(http.client, "HTTPConnection", FakeHTTPConnection)

    session = bench.HttpSession("http://localhost:8000", timeout=5.0)
    # Pre-connect establishes the socket before request timing
    session.connect()
    assert len(created) == 1
    assert created[0].connect_calls == 1

    # First two requests reuse the same keep-alive connection; second gets Connection: close
    r1 = session.request("GET", "/a")
    r2 = session.request("GET", "/b")
    assert r1.status == 200 and r2.status == 200
    assert len(created) == 1
    assert created[0].closed is True

    # Next request opens a new connection, hits RemoteDisconnected, and retries on a fresh one
    r3 = session.request("GET", "/c")
    assert r3.status == 200
    assert len(created) == 3
    assert created[1].closed is True

    # TimeoutError closes the connection and raises BenchmarkError (no raw traceback)
    with pytest.raises(bench.BenchmarkError, match="timed out"):
        session.request("GET", "/timeout")
    assert created[2].closed is True

    # ssl.SSLError also closes the connection and raises BenchmarkError
    with pytest.raises(bench.BenchmarkError, match="tls failure"):
        session.request("GET", "/ssl")
    assert created[3].closed is True
    session.close()
