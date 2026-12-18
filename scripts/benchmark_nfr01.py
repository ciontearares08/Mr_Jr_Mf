#!/usr/bin/env python3
"""Automated latency benchmark for NFR-01 (<= 2 s p95 on warm instances).

Authenticates against a local or deployed (Cloud Run) API, records the initial
cold-start probe and per-endpoint priming request separately from the warm
distribution, and runs sequential + light-concurrent requests against:

  - GET /fields/{id}/overview
  - GET /fields/{id}/timeline
  - GET /fields/{id}/timeline/details
  - GET /fields/{id}/satellite (cached)

Usage:
  BENCH_EMAIL=presenter@example.com BENCH_PASSWORD=... \\
      python3 scripts/benchmark_nfr01.py https://agri-api-...run.app

Exits 0 if all warm p95 latencies are <= --threshold-ms (default 2000 ms) and
every request succeeds with HTTP 2xx; exits 1 on threshold failure or runtime/
HTTP errors; exits 2 on invalid CLI arguments.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import http.client
import json
import math
import os
import ssl
import sys
import threading
import time
import urllib.parse
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ENDPOINTS: tuple[tuple[str, str], ...] = (
    ("overview", "/fields/{field_id}/overview"),
    ("timeline", "/fields/{field_id}/timeline"),
    ("timeline/details", "/fields/{field_id}/timeline/details"),
    ("satellite (cached)", "/fields/{field_id}/satellite"),
)

DEFAULT_BASE_URL = "http://localhost:8000"
DEFAULT_REQUESTS = 30
DEFAULT_CONCURRENT_REQUESTS = 30
DEFAULT_CONCURRENCY = 4
DEFAULT_THRESHOLD_MS = 2000.0
DEFAULT_TIMEOUT_S = 30.0


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    elapsed_ms: float


@dataclass(frozen=True)
class LatencyStats:
    count: int
    errors: int
    min_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    mean_ms: float


@dataclass(frozen=True)
class EndpointResult:
    name: str
    path: str
    first_ms: float
    first_status: int
    sequential: LatencyStats
    concurrent: LatencyStats | None
    passed: bool


@dataclass(frozen=True)
class FieldBenchmarkResult:
    field_id: int
    field_name: str
    endpoints: list[EndpointResult]


@dataclass(frozen=True)
class BenchmarkReport:
    timestamp_utc: str
    target_url: str
    api_base_url: str
    cold_probe_path: str
    cold_probe_status: int
    cold_probe_ms: float
    sequential_requests: int
    concurrent_requests: int
    concurrency: int
    threshold_ms: float
    passed: bool
    fields: list[FieldBenchmarkResult]


class BenchmarkError(RuntimeError):
    """Raised when setup, authentication, or field discovery fails."""


class HttpSession:
    """Minimal keep-alive HTTP/HTTPS client using only the Python stdlib."""

    def __init__(self, base_url: str, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        parsed = urllib.parse.urlsplit(base_url.rstrip("/"))
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise BenchmarkError(f"Invalid base URL: {base_url!r}")
        self.scheme = parsed.scheme
        self.host = parsed.hostname
        self.port = parsed.port or (443 if parsed.scheme == "https" else 80)
        self.base_path = parsed.path.rstrip("/")
        self.timeout = timeout
        self._ssl_ctx = ssl.create_default_context() if self.scheme == "https" else None
        self._conn: http.client.HTTPConnection | None = None

    def _connect(self) -> http.client.HTTPConnection:
        if self._conn is not None:
            return self._conn
        if self.scheme == "https":
            self._conn = http.client.HTTPSConnection(
                self.host,
                self.port,
                timeout=self.timeout,
                context=self._ssl_ctx,
            )
        else:
            self._conn = http.client.HTTPConnection(
                self.host, self.port, timeout=self.timeout
            )
        return self._conn

    def connect(self) -> None:
        """Eagerly establish the TCP/TLS connection before timing warm requests."""
        conn = self._connect()
        if conn.sock is not None:
            return
        try:
            conn.connect()
        except (OSError, http.client.HTTPException) as exc:
            self.close()
            raise BenchmarkError(
                f"Failed to connect to {self.scheme}://{self.host}:{self.port}: {exc}"
            ) from exc

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    def request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        retry_on_disconnect: bool = True,
    ) -> HttpResponse:
        full_path = f"{self.base_path}{path}" if path.startswith("/") else path
        req_headers = {"Connection": "keep-alive"}
        if headers:
            req_headers.update(headers)

        attempts = 2 if retry_on_disconnect else 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            conn = self._connect()
            t0 = time.perf_counter()
            try:
                conn.request(method, full_path, body=body, headers=req_headers)
                resp = conn.getresponse()
                data = resp.read()
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                resp_headers = {k.lower(): v for k, v in resp.getheaders()}
                if resp_headers.get("connection", "").lower() == "close":
                    self.close()
                return HttpResponse(
                    status=resp.status,
                    headers=resp_headers,
                    body=data,
                    elapsed_ms=elapsed_ms,
                )
            except (
                http.client.RemoteDisconnected,
                http.client.BadStatusLine,
                http.client.CannotSendRequest,
                ConnectionResetError,
                BrokenPipeError,
            ) as exc:
                self.close()
                last_exc = exc
                if attempt + 1 >= attempts:
                    break
            except (OSError, http.client.HTTPException) as exc:
                self.close()
                raise BenchmarkError(f"{method} {full_path} failed: {exc}") from exc
        raise BenchmarkError(
            f"{method} {full_path} failed after connection reset: {last_exc}"
        )


def percentile(sorted_values: list[float], p: float) -> float:
    """Compute the p-th percentile (0..100) using linear interpolation (R-7)."""
    if not sorted_values:
        raise ValueError("Cannot compute percentile of an empty list")
    if not 0.0 <= p <= 100.0:
        raise ValueError(f"Percentile must be between 0 and 100, got {p}")
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (len(sorted_values) - 1) * (p / 100.0)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return sorted_values[low]
    fraction = rank - low
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * fraction


def compute_stats(latencies_ms: list[float], errors: int = 0) -> LatencyStats:
    """Compute min, p50, p95, p99, max, and mean in milliseconds."""
    if not latencies_ms:
        return LatencyStats(
            count=0,
            errors=errors,
            min_ms=0.0,
            p50_ms=0.0,
            p95_ms=0.0,
            p99_ms=0.0,
            max_ms=0.0,
            mean_ms=0.0,
        )
    ordered = sorted(latencies_ms)
    return LatencyStats(
        count=len(ordered),
        errors=errors,
        min_ms=ordered[0],
        p50_ms=percentile(ordered, 50.0),
        p95_ms=percentile(ordered, 95.0),
        p99_ms=percentile(ordered, 99.0),
        max_ms=ordered[-1],
        mean_ms=sum(ordered) / len(ordered),
    )


def health_probe_path(base_url: str) -> str:
    """Return the health path relative to base_url.

    Local api.main:app serves /api/health; Cloud Run api.site:app serves
    /api/health at the site root and mounts the API under /api.
    """
    parsed = urllib.parse.urlsplit(base_url.rstrip("/"))
    if parsed.path.rstrip("/").endswith("/api"):
        return "/health"
    return "/api/health"


def probe_cold_start(
    base_url: str, timeout: float = DEFAULT_TIMEOUT_S
) -> tuple[str, int, float]:
    """Send a single unauthenticated health check to capture cold-start latency."""
    path = health_probe_path(base_url)
    session = HttpSession(base_url, timeout=timeout)
    try:
        resp = session.request("GET", path, retry_on_disconnect=False)
    finally:
        session.close()
    if not (200 <= resp.status < 300):
        if resp.status in (301, 302, 307, 308):
            location = resp.headers.get("location", "")
            hint = " (try using https://)" if location.startswith("https://") else ""
            raise BenchmarkError(
                f"Health check GET {path} returned HTTP {resp.status} -> "
                f"{location or 'redirect'}{hint}"
            )
        snippet = resp.body[:200].decode("utf-8", errors="replace")
        raise BenchmarkError(
            f"Health check GET {path} returned HTTP {resp.status}: {snippet}"
        )
    return path, resp.status, resp.elapsed_ms


def authenticate(
    base_url: str, email: str, password: str, timeout: float = DEFAULT_TIMEOUT_S
) -> tuple[str, str]:
    """Authenticate and return (resolved_api_base_url, bearer_token).

    If base_url points to the Cloud Run site root without /api, POST /auth/token
    returns 404/405; we automatically retry against {base_url}/api.
    """
    candidates = [base_url.rstrip("/")]
    parsed = urllib.parse.urlsplit(candidates[0])
    if not parsed.path.rstrip("/").endswith("/api"):
        candidates.append(f"{candidates[0]}/api")

    form_body = urllib.parse.urlencode(
        {"username": email, "password": password}
    ).encode("utf-8")
    headers = {"Content-Type": "application/x-www-form-urlencoded"}

    last_error = ""
    for candidate in candidates:
        session = HttpSession(candidate, timeout=timeout)
        try:
            resp = session.request(
                "POST",
                "/auth/token",
                headers=headers,
                body=form_body,
                retry_on_disconnect=False,
            )
        finally:
            session.close()

        if resp.status == 200:
            try:
                payload = json.loads(resp.body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise BenchmarkError(f"Login returned non-JSON body: {exc}") from exc
            token = payload.get("access_token")
            if not token:
                raise BenchmarkError("Login succeeded but response had no access_token")
            return candidate, str(token)

        snippet = resp.body[:200].decode("utf-8", errors="replace")
        last_error = (
            f"POST {candidate}/auth/token returned HTTP {resp.status}: {snippet}"
        )
        if resp.status not in (404, 405):
            break

    raise BenchmarkError(f"Authentication failed: {last_error}")


def discover_fields(
    api_base_url: str,
    token: str,
    requested_field_ids: list[int] | None,
    all_fields: bool,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> list[tuple[int, str]]:
    """Return [(field_id, field_name), ...] to benchmark."""
    session = HttpSession(api_base_url, timeout=timeout)
    auth_headers = {"Authorization": f"Bearer {token}"}
    try:
        resp = session.request("GET", "/fields", headers=auth_headers)
        if resp.status != 200:
            snippet = resp.body[:200].decode("utf-8", errors="replace")
            raise BenchmarkError(f"GET /fields returned HTTP {resp.status}: {snippet}")
        try:
            fields_data: Any = json.loads(resp.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BenchmarkError(f"GET /fields returned non-JSON body: {exc}") from exc
        if not isinstance(fields_data, list):
            raise BenchmarkError("GET /fields response must be a JSON array")
        if not fields_data:
            raise BenchmarkError("No fields found for the authenticated user")

        try:
            by_id = {
                int(f["id"]): str(f.get("name", f"Field {f['id']}"))
                for f in fields_data
            }
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise BenchmarkError(
                f"GET /fields response contained malformed field entry: {exc}"
            ) from exc

        if requested_field_ids:
            selected: list[tuple[int, str]] = []
            for fid in requested_field_ids:
                if fid not in by_id:
                    raise BenchmarkError(
                        f"Field {fid} not found in user's fields (available: {sorted(by_id)})"
                    )
                selected.append((fid, by_id[fid]))
            return selected

        # Sort by field ID for deterministic ordering
        ordered = sorted(by_id.items())
        if all_fields:
            return ordered
        return [ordered[0]]
    finally:
        session.close()


def run_sequential(
    api_base_url: str,
    path: str,
    token: str,
    count: int,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> LatencyStats:
    """Run `count` sequential GET requests on a single keep-alive session."""
    auth_headers = {"Authorization": f"Bearer {token}"}
    latencies: list[float] = []
    errors = 0
    session = HttpSession(api_base_url, timeout=timeout)
    try:
        try:
            session.connect()
        except BenchmarkError:
            pass  # let each request attempt record its own error
        for _ in range(count):
            try:
                resp = session.request("GET", path, headers=auth_headers)
                if 200 <= resp.status < 300:
                    latencies.append(resp.elapsed_ms)
                else:
                    errors += 1
            except BenchmarkError:
                errors += 1
    finally:
        session.close()
    return compute_stats(latencies, errors=errors)


def run_concurrent(
    api_base_url: str,
    path: str,
    token: str,
    count: int,
    concurrency: int,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> LatencyStats:
    """Run `count` GET requests across `concurrency` worker threads."""
    auth_headers = {"Authorization": f"Bearer {token}"}
    local = threading.local()
    sessions: list[HttpSession] = []
    sessions_lock = threading.Lock()

    def get_session() -> HttpSession:
        sess: HttpSession | None = getattr(local, "session", None)
        if sess is None:
            sess = HttpSession(api_base_url, timeout=timeout)
            local.session = sess
            with sessions_lock:
                sessions.append(sess)
        sess.connect()
        return sess

    def one_request(_: int) -> tuple[bool, float]:
        try:
            sess = get_session()
            resp = sess.request("GET", path, headers=auth_headers)
            if 200 <= resp.status < 300:
                return True, resp.elapsed_ms
            return False, resp.elapsed_ms
        except BenchmarkError:
            return False, 0.0

    latencies: list[float] = []
    errors = 0
    workers = max(1, min(concurrency, count))
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for ok, elapsed_ms in pool.map(one_request, range(count)):
                if ok:
                    latencies.append(elapsed_ms)
                else:
                    errors += 1
    finally:
        for sess in sessions:
            sess.close()

    return compute_stats(latencies, errors=errors)


def benchmark_endpoint(
    api_base_url: str,
    name: str,
    path: str,
    token: str,
    sequential_requests: int,
    concurrent_requests: int,
    concurrency: int,
    threshold_ms: float,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> EndpointResult:
    """Prime one request (recorded separately), then run warm sequential + concurrent."""
    auth_headers = {"Authorization": f"Bearer {token}"}
    prime_session = HttpSession(api_base_url, timeout=timeout)
    try:
        first_resp = prime_session.request("GET", path, headers=auth_headers)
    finally:
        prime_session.close()

    first_ok = 200 <= first_resp.status < 300
    seq_stats = run_sequential(
        api_base_url, path, token, sequential_requests, timeout=timeout
    )
    conc_stats: LatencyStats | None = None
    if concurrent_requests > 0:
        conc_stats = run_concurrent(
            api_base_url,
            path,
            token,
            concurrent_requests,
            concurrency=concurrency,
            timeout=timeout,
        )

    seq_pass = (
        seq_stats.errors == 0
        and seq_stats.count == sequential_requests
        and seq_stats.p95_ms <= threshold_ms
    )
    conc_pass = True
    if conc_stats is not None:
        conc_pass = (
            conc_stats.errors == 0
            and conc_stats.count == concurrent_requests
            and conc_stats.p95_ms <= threshold_ms
        )

    return EndpointResult(
        name=name,
        path=path,
        first_ms=first_resp.elapsed_ms,
        first_status=first_resp.status,
        sequential=seq_stats,
        concurrent=conc_stats,
        passed=first_ok and seq_pass and conc_pass,
    )


def run_benchmark(
    *,
    base_url: str,
    email: str,
    password: str,
    field_ids: list[int] | None = None,
    all_fields: bool = False,
    sequential_requests: int = DEFAULT_REQUESTS,
    concurrent_requests: int = DEFAULT_CONCURRENT_REQUESTS,
    concurrency: int = DEFAULT_CONCURRENCY,
    threshold_ms: float = DEFAULT_THRESHOLD_MS,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> BenchmarkReport:
    """Execute the full NFR-01 benchmark and return a structured report."""
    cold_path, cold_status, cold_ms = probe_cold_start(base_url, timeout=timeout)
    api_base_url, token = authenticate(base_url, email, password, timeout=timeout)
    selected_fields = discover_fields(
        api_base_url,
        token,
        requested_field_ids=field_ids,
        all_fields=all_fields,
        timeout=timeout,
    )

    field_results: list[FieldBenchmarkResult] = []
    all_passed = True
    for fid, fname in selected_fields:
        ep_results: list[EndpointResult] = []
        for ep_name, ep_template in ENDPOINTS:
            ep_path = ep_template.format(field_id=fid)
            res = benchmark_endpoint(
                api_base_url=api_base_url,
                name=ep_name,
                path=ep_path,
                token=token,
                sequential_requests=sequential_requests,
                concurrent_requests=concurrent_requests,
                concurrency=concurrency,
                threshold_ms=threshold_ms,
                timeout=timeout,
            )
            ep_results.append(res)
            if not res.passed:
                all_passed = False
        field_results.append(
            FieldBenchmarkResult(field_id=fid, field_name=fname, endpoints=ep_results)
        )

    return BenchmarkReport(
        timestamp_utc=dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        target_url=base_url.rstrip("/"),
        api_base_url=api_base_url,
        cold_probe_path=cold_path,
        cold_probe_status=cold_status,
        cold_probe_ms=cold_ms,
        sequential_requests=sequential_requests,
        concurrent_requests=concurrent_requests,
        concurrency=concurrency,
        threshold_ms=threshold_ms,
        passed=all_passed,
        fields=field_results,
    )


def format_markdown(report: BenchmarkReport) -> str:
    """Render the benchmark report as a Markdown document with latency tables."""
    verdict = "PASS" if report.passed else "FAIL"
    lines: list[str] = [
        f"# NFR-01 Latency Benchmark ({verdict})",
        "",
        f"- **Timestamp (UTC):** {report.timestamp_utc}",
        f"- **Target URL:** `{report.target_url}` (API base: `{report.api_base_url}`)",
        f"- **Threshold:** warm p95 <= {report.threshold_ms:.0f} ms",
        f"- **Workload:** {report.sequential_requests} sequential"
        + (
            f" + {report.concurrent_requests} concurrent (c={report.concurrency})"
            if report.concurrent_requests > 0
            else ""
        )
        + " warm requests per endpoint",
        (
            f"- **Initial service probe (`GET {report.cold_probe_path}`):** "
            f"{report.cold_probe_ms:.1f} ms (HTTP {report.cold_probe_status})"
        ),
        "",
    ]

    for field in report.fields:
        lines.append(f"## Field {field.field_id}: {field.field_name}")
        lines.append("")
        lines.append("### Warm Sequential Latency (ms)")
        lines.append("")
        lines.append(
            "| Endpoint | First (ms) | N | Err | Min | p50 | p95 | p99 | Max | Status |"
        )
        lines.append(
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |"
        )
        for ep in field.endpoints:
            s = ep.sequential
            ep_ok = (
                200 <= ep.first_status < 300
                and s.errors == 0
                and s.p95_ms <= report.threshold_ms
            )
            lines.append(
                f"| `GET {ep.path}` | {ep.first_ms:.1f} | {s.count} | {s.errors} | "
                f"{s.min_ms:.1f} | {s.p50_ms:.1f} | {s.p95_ms:.1f} | "
                f"{s.p99_ms:.1f} | {s.max_ms:.1f} | {'PASS' if ep_ok else 'FAIL'} |"
            )
        lines.append("")

        if report.concurrent_requests > 0:
            lines.append(f"### Warm Concurrent Latency (c={report.concurrency}, ms)")
            lines.append("")
            lines.append(
                "| Endpoint | N | Err | Min | p50 | p95 | p99 | Max | Status |"
            )
            lines.append(
                "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |"
            )
            for ep in field.endpoints:
                c = ep.concurrent
                if c is None:
                    continue
                c_ok = c.errors == 0 and c.p95_ms <= report.threshold_ms
                lines.append(
                    f"| `GET {ep.path}` | {c.count} | {c.errors} | "
                    f"{c.min_ms:.1f} | {c.p50_ms:.1f} | {c.p95_ms:.1f} | "
                    f"{c.p99_ms:.1f} | {c.max_ms:.1f} | {'PASS' if c_ok else 'FAIL'} |"
                )
            lines.append("")

    return "\n".join(lines)


def format_json(report: BenchmarkReport) -> str:
    """Render the benchmark report as formatted JSON."""
    return json.dumps(asdict(report), indent=2) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run NFR-01 latency benchmarks (<= 2 s warm p95)."
    )
    parser.add_argument(
        "base_url",
        nargs="?",
        default=os.environ.get("BENCH_BASE_URL", DEFAULT_BASE_URL),
        help=f"Target API or site base URL (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--email",
        default=os.environ.get("BENCH_EMAIL") or os.environ.get("SMOKE_EMAIL"),
        help="Account email (default: $BENCH_EMAIL or $SMOKE_EMAIL)",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("BENCH_PASSWORD") or os.environ.get("SMOKE_PASSWORD"),
        help=(
            "Account password; prefer $BENCH_PASSWORD or $SMOKE_PASSWORD "
            "to avoid exposing secrets in shell history or process lists"
        ),
    )
    parser.add_argument(
        "--field-id",
        type=int,
        action="append",
        dest="field_ids",
        help="Field ID to benchmark (repeatable; defaults to first accessible field)",
    )
    parser.add_argument(
        "--all-fields",
        action="store_true",
        help="Benchmark every accessible field returned by GET /fields",
    )
    parser.add_argument(
        "-n",
        "--requests",
        type=int,
        default=DEFAULT_REQUESTS,
        help=f"Warm sequential requests per endpoint (default: {DEFAULT_REQUESTS})",
    )
    parser.add_argument(
        "--concurrent-requests",
        type=int,
        default=DEFAULT_CONCURRENT_REQUESTS,
        help=(
            "Warm concurrent requests per endpoint, 0 to skip "
            f"(default: {DEFAULT_CONCURRENT_REQUESTS})"
        ),
    )
    parser.add_argument(
        "-c",
        "--concurrency",
        type=int,
        default=DEFAULT_CONCURRENCY,
        help=f"Concurrent workers (default: {DEFAULT_CONCURRENCY})",
    )
    parser.add_argument(
        "--threshold-ms",
        type=float,
        default=DEFAULT_THRESHOLD_MS,
        help=f"Maximum allowed warm p95 in ms (default: {DEFAULT_THRESHOLD_MS:.0f})",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_S,
        help=f"Per-request HTTP timeout in seconds (default: {DEFAULT_TIMEOUT_S:.0f})",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json", "both"),
        default="markdown",
        help="Output format written to stdout (default: markdown)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        help="Optional path to save the JSON report",
    )
    parser.add_argument(
        "--markdown-out",
        type=Path,
        help="Optional path to save the Markdown report",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.email or not args.password:
        parser.error(
            "Credentials required: pass --email/--password or set "
            "BENCH_EMAIL/BENCH_PASSWORD (or SMOKE_EMAIL/SMOKE_PASSWORD)."
        )
    if args.requests < 1:
        parser.error("--requests must be at least 1")
    if args.concurrent_requests < 0:
        parser.error("--concurrent-requests must be >= 0")
    if args.concurrency < 1:
        parser.error("--concurrency must be at least 1")
    if args.threshold_ms <= 0:
        parser.error("--threshold-ms must be positive")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    try:
        report = run_benchmark(
            base_url=args.base_url,
            email=args.email,
            password=args.password,
            field_ids=args.field_ids,
            all_fields=args.all_fields,
            sequential_requests=args.requests,
            concurrent_requests=args.concurrent_requests,
            concurrency=args.concurrency,
            threshold_ms=args.threshold_ms,
            timeout=args.timeout,
        )
    except BenchmarkError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    md_text = format_markdown(report)
    json_text = format_json(report)

    if args.markdown_out:
        args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_out.write_text(md_text, encoding="utf-8")
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json_text, encoding="utf-8")

    if args.format == "markdown":
        sys.stdout.write(md_text)
    elif args.format == "json":
        sys.stdout.write(json_text)
    else:
        sys.stdout.write(md_text)
        sys.stdout.write("\n---\n\n")
        sys.stdout.write(json_text)

    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
