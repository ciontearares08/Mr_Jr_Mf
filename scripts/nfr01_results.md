# NFR-01 Latency Benchmark Results

Measured on 2026-12-18 with [`scripts/benchmark_nfr01.py`](benchmark_nfr01.py) against both the deployed Google Cloud Run service (`europe-north1`, `agri-api`, 512 MiB, `min-instances=0`, `max-instances=2`, Cloud SQL `db-f1-micro`) and a local FastAPI + Docker PostgreSQL 17 stack.

Workload per endpoint: 1 priming request (recorded separately) followed by **30 sequential** and **30 concurrent (`c=4`)** warm requests over pre-connected persistent HTTP/1.1 keep-alive sockets. Percentiles use linear interpolation (R-7). NFR-01 target: **warm p95 <= 2000 ms**.

Raw machine-readable outputs:
- Cloud Run: [`scripts/nfr01_results_cloudrun.json`](nfr01_results_cloudrun.json)
- Local stack: [`scripts/nfr01_results_local.json`](nfr01_results_local.json)

## Cold-Start Measurement (Cloud Run, `min-instances=0`)

Because `deploy/gcp/deploy.sh` deploys `agri-api` with `--min-instances=0 --max-instances=2`, an idle service scales to zero and pays container startup + Cloud SQL socket initialization on the first request:

```bash
curl -sS -w '\nHTTP %{http_code} time=%{time_total}s\n' \
  https://agri-api-oavl4u4fgq-lz.a.run.app/api/health
```

- **Scaled-to-zero cold start (`GET /api/health`):** `9708.1 ms` (HTTP 200)

> **Note on Cloud Run scale-out:** Because `max-instances=2` and `min-instances=0`, a concurrent burst can trigger a second Cloud Run instance cold start during a warm run. Deploying with `--min-instances=1` eliminates idle cold starts at the cost of continuous instance billing.

---

## Deployed Cloud Run (`PASS`, exit 0)

Command:

```bash
BENCH_EMAIL=presenter@example.com BENCH_PASSWORD="$PW" \
  python3 scripts/benchmark_nfr01.py https://agri-api-oavl4u4fgq-lz.a.run.app \
  --all-fields -n 30 --concurrent-requests 30 -c 4 \
  --json-out scripts/nfr01_results_cloudrun.json
```

- **Verdict:** **PASS** (exit code `0`)
- **Timestamp (UTC):** `2026-12-18T07:44:50Z`
- **Target URL:** `https://agri-api-oavl4u4fgq-lz.a.run.app` (API base: `https://agri-api-oavl4u4fgq-lz.a.run.app/api`)
- **Threshold:** warm p95 <= 2000 ms
- **Workload:** 30 sequential + 30 concurrent (c=4) warm requests per endpoint
- **Initial service probe (`GET /api/health`, instance already warm from prior run):** `417.8 ms` (HTTP 200)

### Field 1: Amager winter wheat

#### Warm Sequential Latency (ms)

| Endpoint | First (ms) | N | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/1/overview` | 213.1 | 30 | 0 | 123.9 | 219.1 | 283.0 | 409.3 | 446.4 | PASS |
| `GET /fields/1/timeline` | 205.6 | 30 | 0 | 92.8 | 123.9 | 222.3 | 230.9 | 234.4 | PASS |
| `GET /fields/1/timeline/details` | 1092.8 | 30 | 0 | 203.4 | 246.8 | 533.5 | 601.5 | 611.1 | PASS |
| `GET /fields/1/satellite` | 194.5 | 30 | 0 | 70.1 | 101.5 | 172.4 | 184.3 | 184.4 | PASS |

#### Warm Concurrent Latency (c=4, ms)

| Endpoint | N | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/1/overview` | 30 | 0 | 164.1 | 220.2 | 264.7 | 286.8 | 290.7 | PASS |
| `GET /fields/1/timeline` | 30 | 0 | 128.1 | 211.8 | 382.9 | 465.0 | 475.9 | PASS |
| `GET /fields/1/timeline/details` | 30 | 0 | 623.3 | 873.4 | 1691.2 | 1959.2 | 2006.8 | PASS |
| `GET /fields/1/satellite` | 30 | 0 | 76.7 | 105.7 | 170.0 | 171.4 | 171.7 | PASS |

### Field 2: Flakkebjerg winter wheat

#### Warm Sequential Latency (ms)

| Endpoint | First (ms) | N | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/2/overview` | 362.5 | 30 | 0 | 129.2 | 217.5 | 238.9 | 340.0 | 379.2 | PASS |
| `GET /fields/2/timeline` | 194.8 | 30 | 0 | 94.4 | 219.4 | 233.9 | 332.0 | 370.4 | PASS |
| `GET /fields/2/timeline/details` | 957.9 | 30 | 0 | 410.9 | 594.4 | 729.2 | 802.1 | 825.1 | PASS |
| `GET /fields/2/satellite` | 256.2 | 30 | 0 | 71.9 | 106.0 | 156.1 | 158.5 | 159.4 | PASS |

#### Warm Concurrent Latency (c=4, ms)

| Endpoint | N | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/2/overview` | 30 | 0 | 149.8 | 214.1 | 301.6 | 357.7 | 360.8 | PASS |
| `GET /fields/2/timeline` | 30 | 0 | 141.8 | 217.4 | 224.1 | 226.5 | 227.4 | PASS |
| `GET /fields/2/timeline/details` | 30 | 0 | 418.2 | 892.5 | 1760.7 | 1799.6 | 1806.9 | PASS |
| `GET /fields/2/satellite` | 30 | 0 | 76.8 | 216.9 | 351.4 | 362.5 | 363.1 | PASS |

---

## Local Stack (`PASS`, exit 0)

Command:

```bash
BENCH_EMAIL=farmer@example.com BENCH_PASSWORD=password123 \
  python3 scripts/benchmark_nfr01.py http://127.0.0.1:8000 \
  --all-fields -n 30 --concurrent-requests 30 -c 4 \
  --json-out scripts/nfr01_results_local.json
```

- **Verdict:** **PASS** (exit code `0`)
- **Timestamp (UTC):** `2026-12-18T07:43:34Z`
- **Target URL:** `http://127.0.0.1:8000` (API base: `http://127.0.0.1:8000`)
- **Threshold:** warm p95 <= 2000 ms
- **Workload:** 30 sequential + 30 concurrent (c=4) warm requests per endpoint
- **Initial service probe (`GET /api/health`):** `1.8 ms` (HTTP 200)

### Field 1: Vestamager demo field

#### Warm Sequential Latency (ms)

| Endpoint | First (ms) | N | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/1/overview` | 21.1 | 30 | 0 | 12.8 | 13.7 | 15.0 | 24.3 | 28.0 | PASS |
| `GET /fields/1/timeline` | 10.8 | 30 | 0 | 8.4 | 9.0 | 9.8 | 9.9 | 9.9 | PASS |
| `GET /fields/1/timeline/details` | 27.6 | 30 | 0 | 23.9 | 25.4 | 91.5 | 93.6 | 94.2 | PASS |
| `GET /fields/1/satellite` | 7.4 | 30 | 0 | 2.7 | 3.2 | 3.4 | 3.4 | 3.4 | PASS |

#### Warm Concurrent Latency (c=4, ms)

| Endpoint | N | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/1/overview` | 30 | 0 | 20.1 | 47.3 | 113.0 | 125.2 | 130.1 | PASS |
| `GET /fields/1/timeline` | 30 | 0 | 16.3 | 27.6 | 35.4 | 37.3 | 37.8 | PASS |
| `GET /fields/1/timeline/details` | 30 | 0 | 48.7 | 119.8 | 174.4 | 178.5 | 179.9 | PASS |
| `GET /fields/1/satellite` | 30 | 0 | 7.1 | 8.9 | 13.0 | 21.1 | 24.3 | PASS |

---

## Summary for Chapter 9 (`sections/09_testing.tex`)

- **NFR-01 verdict (warm instances):** **Verified (PASS)** on both the deployed Cloud Run service and the local stack — every endpoint stayed at or below `2000 ms` p95 across 30 sequential and 30 concurrent (`c=4`) warm requests with zero errors.
  - **Cloud Run warm sequential p95:** `overview` `238.9`–`283.0 ms`, `timeline` `222.3`–`233.9 ms`, `timeline/details` `533.5`–`729.2 ms`, cached `satellite` `156.1`–`172.4 ms`.
  - **Cloud Run warm concurrent (`c=4`) p95:** `overview` `264.7`–`301.6 ms`, `timeline` `224.1`–`382.9 ms`, `timeline/details` `1691.2`–`1760.7 ms`, cached `satellite` `170.0`–`351.4 ms`.
  - **Local stack warm p95:** `3.4`–`91.5 ms` sequential; `13.0`–`174.4 ms` concurrent (`c=4`).
- **Caveats:**
  - **Scale-to-zero cold start:** `GET /api/health` took `9708.1 ms` when `agri-api` scaled up from zero (`min-instances=0`). Setting `--min-instances=1` avoids cold starts for live demos.
  - **Uncached Sentinel-2 fetch:** The first request to `GET /fields/{id}/satellite` before observations are cached in PostgreSQL downloads from Copernicus (~`5.3 s` observed locally); subsequent cached requests complete in `3.4`–`351.4 ms` p95.
  - **Heavyweight endpoint headroom:** `GET /fields/{id}/timeline/details` has the tightest margin on Cloud Run under `c=4` concurrency (`1691.2`–`1760.7 ms` p95) because it loads all ensemble daily simulation rows from `db-f1-micro` and computes daily percentiles per request.
