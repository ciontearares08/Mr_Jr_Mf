# NFR-01 Latency Benchmark Results

Measured on 2026-12-18 with [`scripts/benchmark_nfr01.py`](benchmark_nfr01.py) against both the deployed Google Cloud Run service (`europe-north1`, `agri-api`, 512 MiB, `min-instances=0`, Cloud SQL `db-f1-micro`) and a local FastAPI + Docker PostgreSQL stack.

Workload per endpoint: 1 priming request (recorded separately) followed by **30 sequential** and **30 concurrent (`c=4`)** warm requests using persistent HTTP/1.1 keep-alive connections. Percentiles use linear interpolation (R-7). NFR-01 target: **warm p95 <= 2000 ms**.

## Cold-Start Measurements (Cloud Run)

Because `agri-api` is deployed with `--min-instances=0` (`deploy/gcp/deploy.sh`), an idle service scales to zero and pays container startup + database connection overhead on the first request:

- **Scaled-to-zero cold start (`GET /api/health`):** `9708.1 ms` (HTTP 200)
- **Subsequent cold-probe (`GET /api/health` on start of benchmark run):** `2059.9 ms` (HTTP 200)
- **Local `GET /api/health`:** `2.2 ms` (HTTP 200)

## Deployed Cloud Run (`https://agri-api-oavl4u4fgq-lz.a.run.app`)

Measured at `2026-12-18T07:38:22Z` on the two seeded demo fields (`presenter@example.com`).

### Field 1: Amager winter wheat

#### Warm Sequential (N=30, ms)

| Endpoint | First (ms) | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/1/overview` | 629.0 | 0 | 179.7 | 229.0 | 524.7 | 635.9 | 656.6 | PASS |
| `GET /fields/1/timeline` | 631.4 | 0 | 101.7 | 217.2 | 353.6 | 423.5 | 448.4 | PASS |
| `GET /fields/1/timeline/details` | 6436.8 | 0 | 428.9 | 1084.5 | 2608.9 | 3467.5 | 3810.9 | FAIL |
| `GET /fields/1/satellite` (cached) | 466.5 | 0 | 67.7 | 115.7 | 151.2 | 291.4 | 348.3 | PASS |

#### Warm Concurrent (N=30, c=4, ms)

| Endpoint | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/1/overview` | 0 | 196.1 | 232.0 | 556.1 | 622.6 | 623.4 | PASS |
| `GET /fields/1/timeline` | 0 | 137.3 | 250.0 | 639.7 | 654.6 | 660.2 | PASS |
| `GET /fields/1/timeline/details` | 0 | 1286.7 | 2290.8 | 5856.0 | 8805.7 | 9824.2 | FAIL |
| `GET /fields/1/satellite` (cached) | 0 | 84.3 | 134.2 | 429.8 | 432.1 | 432.5 | PASS |

### Field 2: Flakkebjerg winter wheat

#### Warm Sequential (N=30, ms)

| Endpoint | First (ms) | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/2/overview` | 407.3 | 0 | 117.9 | 220.0 | 268.1 | 299.4 | 308.4 | PASS |
| `GET /fields/2/timeline` | 376.5 | 0 | 194.5 | 234.5 | 645.4 | 787.4 | 836.9 | PASS |
| `GET /fields/2/timeline/details` | 1755.5 | 0 | 403.8 | 472.6 | 1228.4 | 1596.1 | 1716.3 | PASS |
| `GET /fields/2/satellite` (cached) | 200.1 | 0 | 71.7 | 122.1 | 208.5 | 212.1 | 213.3 | PASS |

#### Warm Concurrent (N=30, c=4, ms)

| Endpoint | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/2/overview` | 0 | 159.4 | 221.7 | 429.1 | 432.4 | 433.7 | PASS |
| `GET /fields/2/timeline` | 0 | 127.6 | 223.5 | 588.6 | 653.7 | 654.7 | PASS |
| `GET /fields/2/timeline/details` | 0 | 688.6 | 1299.1 | 3642.1 | 5127.8 | 5689.2 | FAIL |
| `GET /fields/2/satellite` (cached) | 0 | 78.8 | 124.1 | 348.6 | 349.3 | 349.5 | PASS |

## Local Stack (`http://127.0.0.1:8000` + Docker PostgreSQL 17)

Measured at `2026-12-18T07:39:17Z` on the dev-seeded field (`farmer@example.com`, Field 1: Vestamager demo field). The priming call to `GET /fields/1/satellite` (`5296.9 ms`) performed the initial Sentinel-2 download from Copernicus; subsequent calls served from the PostgreSQL cache.

#### Warm Sequential (N=30, ms)

| Endpoint | First (ms) | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/1/overview` | 29.2 | 0 | 18.1 | 19.3 | 20.9 | 31.9 | 36.1 | PASS |
| `GET /fields/1/timeline` | 13.4 | 0 | 11.8 | 12.5 | 13.9 | 14.2 | 14.3 | PASS |
| `GET /fields/1/timeline/details` | 39.1 | 0 | 33.2 | 35.7 | 105.8 | 107.1 | 107.2 | PASS |
| `GET /fields/1/satellite` (cached) | 5296.9 | 0 | 4.3 | 5.6 | 10.1 | 11.4 | 11.7 | PASS |

#### Warm Concurrent (N=30, c=4, ms)

| Endpoint | Err | Min | p50 | p95 | p99 | Max | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /fields/1/overview` | 0 | 33.3 | 69.2 | 143.4 | 153.4 | 155.7 | PASS |
| `GET /fields/1/timeline` | 0 | 26.4 | 41.3 | 54.2 | 64.8 | 68.1 | PASS |
| `GET /fields/1/timeline/details` | 0 | 71.7 | 144.9 | 239.3 | 251.2 | 255.6 | PASS |
| `GET /fields/1/satellite` (cached) | 0 | 9.9 | 15.9 | 34.4 | 44.8 | 45.6 | PASS |

## Summary for Chapter 9 (`sections/09_testing.tex`)

- **Local stack:** All 4 endpoints pass NFR-01 (`<= 2000 ms` warm p95) both sequentially (`10.1`–`105.8 ms` p95) and under `c=4` concurrency (`34.4`–`239.3 ms` p95).
- **Deployed Cloud Run (warm instances):** `overview` (`268.1`–`556.1 ms` p95), `timeline` (`353.6`–`645.4 ms` p95), and cached `satellite` (`151.2`–`429.8 ms` p95) all comfortably meet the `<= 2000 ms` p95 target under both sequential and `c=4` concurrent load.
- **Bottlenecks identified:**
  1. **Scale-to-zero cold starts:** `min-instances=0` causes ~9.7 s cold-start latency on the first request after idle. Keeping `--min-instances=1` eliminates cold starts at the cost of continuous instance billing.
  2. **`GET /fields/{id}/timeline/details` on Cloud Run:** Passes sequentially on Field 2 (`1228.4 ms` p95), but exceeds `2000 ms` sequentially on Field 1 (`2608.9 ms` p95) and under `c=4` concurrency on both fields (`3642.1`–`5856.0 ms` p95) because it loads all ensemble daily simulation rows from the shared-core `db-f1-micro` Cloud SQL instance and computes daily percentiles in Python per request.
