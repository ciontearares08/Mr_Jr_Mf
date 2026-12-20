# Agricultural Simulation project
This codebase was written for AAU MsC Computer Engineering 4th groups group project

# IMPORTANT !!!
Before the first start, copy `example.env` to `.env` in the repo root and set `JWT_SECRET_KEY`. Without it, docker compose won't start.

After pulling, run the setup command of each app in its devcontainer:
1. `make api-setup` (installs deps and runs the migrations)
2. `make web-setup`
3. `make sim-setup`

# Layout
The project has four main parts. The three apps are stored in the apps directory, and the database runs in docker compose:
## Web
This is where the react frontend lives

The frontend uses these main libraries for its work:
- React + Vite - Used for the app and dev server
- Tailwind + shadcn - Used for styling and UI components
- React Router - Used for page routing
- Leaflet + Geoman - Used for the field map and drawing field boundaries
- Recharts - Used for charts
- Vitest + Testing Library - Used for the frontend tests

## API
This is where the backend lives

The backend uses these main libraries for its work:
- FastAPI - Used for the actual API routing work
- SQLAlchemy - Used for defining database models
- Pydantic - Used for defining API requests and data returned
- Alembic - Used to create migrations for the models defined with SQLAlchemy
- GeoAlchemy2, Shapely, pyproj - Used for field boundaries and mapping fields to DMI grid cells
- httpx - Used to download weather data from DMI and Sentinel-2 data from Copernicus

## Sim
This is where the APSIM simulation service lives

It has `GET /sim/health`, `GET /sim/model-info` and `POST /sim/simulate`, which runs the APSIM wheat model in `models/wheat.apsimx` and returns one row per day of the season. It calls APSIM's own `Models` program directly, so apsimNGpy is not used.
APSIM is installed in the APSIM Simulation devcontainer.

## Database
PostgreSQL with PostGIS, runs as the `db` service in docker compose on port 5432

## Common commands

Run `make` in the repo root to list every command. These are the ones you'll use most:

- `make api-setup` installs the API dependencies and applies migrations, `make web-setup` installs the web dependencies, and `make sim-setup` installs the sim dependencies. Run them after pulling.
- `make api-dev` starts the API on port 8000, `make web-dev` starts the web app on port 5173, and `make sim-dev` starts the sim service on port 8001.
- `make migration m="describe the change"` generates a migration from your model changes, `make migrate` applies it, and `make migrate-down` rolls back the latest one.
- `make db-seed` adds the dev users and field from [seed.py](apps/api/src/api/db/seed.py), and `make db-fresh` drops the whole schema, runs all migrations and seeds again. Both need `APP_ENV=development` in `.env` (copy it from `example.env`).
- When the migrations are stuck, run `make db-nuke` on the host. It deletes the database volume, even with the containers stopped, and the next start creates an empty database.
- `make api-check` and `make web-check` run the same checks as CI. `make sim-check` runs the sim lint and tests.
- `make api-types` regenerates the frontend API types from the running API. Run it in the Web devcontainer while the API is running.

Run API commands in the API devcontainer, Web commands in the Web devcontainer, and Sim commands in the APSIM Simulation devcontainer.

A pre-commit hook lints the files you stage. To skip it for one commit, run `git commit --no-verify`.

On Windows without WSL you won't have `make`. Run `docker compose up` on the host, then run `make` inside the devcontainers. Run `uv` commands only inside the devcontainers, not on Windows.

## Smoke test

[scripts/smoke.sh](scripts/smoke.sh) checks the core path against a running API: health, log in, list fields, create a field, wait for its job, then read the overview and the timeline. It prints one line per step and stops with a non-zero exit code at the first failure. It needs `curl` and `jq`.

```bash
SMOKE_EMAIL=test-user@example.com SMOKE_PASSWORD=... scripts/smoke.sh http://localhost:8000
```

- Use a test user with a confirmed email, never a real account. The script reads the email and password only from these variables.
- The script creates a new field named "Smoke test" plus the time for that user each time it runs. Delete it afterwards, or set `SMOKE_FIELD_ID` to check an existing field instead.
- The worker and the sim must run, or the job never finishes. The script waits up to `SMOKE_TIMEOUT` seconds (default 600).
- The base URL defaults to `http://localhost:8000`. For the cloud, pass the API URL.

## Latency benchmark (NFR-01)

[scripts/benchmark_nfr01.py](scripts/benchmark_nfr01.py) measures response-time percentiles (min, p50, p95, p99, max) for `GET /fields/{id}/overview`, `/timeline`, `/timeline/details`, and `/satellite` (cached) using both sequential and light-concurrent warm requests, separating the initial cold-start probe and per-endpoint priming request from the warm distribution. It exits `0` on pass, `1` if any warm p95 exceeds `--threshold-ms` (default `2000` ms) or any request fails, and `2` on invalid CLI arguments. It uses only the Python 3 standard library.

```bash
BENCH_EMAIL=presenter@example.com BENCH_PASSWORD=... \
  python3 scripts/benchmark_nfr01.py https://agri-api-...run.app --all-fields
```

Latest measured numbers (Cloud Run and local) are recorded in [scripts/nfr01_results.md](scripts/nfr01_results.md).

# Deploy

The app runs on Google Cloud in `europe-north1` (Finland), chosen in S3-07. The scripts in [deploy/](deploy/) do every step, so anyone with access to the project can repeat it.

| Part | Runs on | Who can reach it |
| :--- | :------ | :--------------- |
| Site | Cloud Run service `agri-api`: FastAPI serves the React app, and the API under `/api/` | Everyone: this is the link to share |
| Worker | Cloud Run worker pool `agri-worker`, one instance | Nobody: it has no address |
| Sim | Cloud Run service `agri-sim`, 2 CPUs and 2 GiB | Only the worker's service account, over internal VPC ingress (`--ingress=internal`) |
| LLM | Cloud Run service `agri-llm`, the health summary model (see [Health summary LLM](#health-summary-llm)) | Only the worker's service account, over internal VPC ingress (`--ingress=internal`) |
| Database | Cloud SQL `agri-db`, PostgreSQL 17 with PostGIS | Only Cloud Run, through the Cloud SQL socket |
| Migrations | Cloud Run job `agri-migrate`, runs `alembic upgrade head` | Runs on every deploy |
| App database user | Cloud Run job `agri-db-user`, keeps the rights of `agri_app` up to date | Runs on every deploy, after the migrations |
| Demo seed | Cloud Run job `agri-seed`, runs `python -m api.db.demo_seed` | Runs when you run `seed.sh` |

The browser only talks to `agri-api`. It gets the React app and calls the API at `/api/...` on the same address, so the refresh cookie works. The browser would not send the cookie between two different `run.app` addresses.

## First deploy

You need the Owner role on the project, because `setup.sh` gives the service accounts their roles. Use [Cloud Shell](https://shell.cloud.google.com) in the browser. It has `gcloud`, `git` and `openssl`.

1. Get the code and pick the project. The repo is public, so `git clone` needs no GitHub sign-in:
   ```bash
   git clone https://github.com/ciontearares08/Mr_Jr_Mf.git && cd Mr_Jr_Mf
   gcloud config set project YOUR_PROJECT_ID
   ```
2. Cloud Shell already runs inside tmux, so a disconnect does not stop a long script. If Cloud Shell disconnects, open it again: it reconnects to the same session. In WSL or a Mac terminal, start one yourself with `tmux new -s deploy`.
3. Set up the project once. This creates the image repository, the database, the secrets and one service account per part. It takes about 10 minutes. Run it a second time: it must skip everything.
   ```bash
   bash deploy/gcp/setup.sh
   ```
4. Make sure that the database password is not in gcloud's log. This command must print nothing:
   ```bash
   grep -rl postgresql+psycopg "$(gcloud info --format='value(logs.logs_dir)')"
   ```
5. Build and deploy. The first build takes 10 to 20 minutes, because the sim image downloads .NET and APSIM. The last lines print the link to the app.
   ```bash
   bash deploy/gcp/deploy.sh
   ```

## Every later deploy

Pull the code you want to deploy, then run `bash deploy/gcp/deploy.sh` again. It tags the images with the git commit, migrates the database, updates the app's database user, and deploys the sim, the site and the worker.

If the pull changed `deploy/gcp/setup.sh` or `config.sh`, run `bash deploy/gcp/setup.sh` first. It is safe to run again, and it gives new roles and secrets before the deploy needs them.

## Deploy on merge to main

GitHub Actions can run `deploy.sh` after every push to main (`.github/workflows/deploy.yml`). It first runs the API, web and sim checks, and it deploys only when all of them pass. It signs in to Google Cloud with Workload Identity Federation, so GitHub stores no key, and only this repository's main branch can deploy.

To turn it on, do these steps once:

1. Run `bash deploy/gcp/ci.sh` from the repo root, as a project owner. It makes the deployer service account `agri-deploy` and the identity pool, and writes `deploy/gcp/ci.env`.
2. Commit `deploy/gcp/ci.env` and merge it to main. The file holds no secret.

Every later push to main that changes `apps/`, `deploy/` or the workflow then deploys. To deploy by hand, open Actions in GitHub, select Deploy, and click Run workflow. Only one deploy runs at a time.

The automatic deploy skips step 6 of `deploy.sh`, because the deployer may not change secret access. `llm.sh`, `seed.sh` and the scripts that store secrets stay manual. To stop the automatic deploys, run `gcloud iam workload-identity-pools delete github --location=global`.

The checks also scan for known vulnerabilities (NFR-19): `pip-audit` for the API and sim packages, `npm audit` for the web app, and Trivy for the API and sim images. They fail on high or critical findings that have a fix, so a new finding also stops the deploy. Update the package if you can. If a finding must wait, accept it with a reason and the date: put an image finding in `.trivyignore`, and a Python finding as `--ignore-vuln ID` on the pip-audit line in `api.yml` or `sim.yml`.

The sim check builds its image from the GitHub Actions cache, so the layer that installs the Debian updates can be older than a new Debian fix. Trivy then still finds the old package and the automatic deploy stops. Until the cache is refreshed, deploy by hand from Cloud Shell with `bash deploy/gcp/deploy.sh`: Cloud Build builds without that cache.

## Demo data

Run `bash deploy/gcp/seed.sh` the day before a demo, never during it. The first time, it asks for the two demo passwords (at least 12 characters) and stores them in Secret Manager. It creates the presenter, the farmer and two fields, and queues their jobs. Wait until both jobs are `done`. The first job in each DMI cell downloads years of weather, so this takes several minutes.

The presenter is also the admin. The Admin link in the navbar opens `/admin`, which shows the counts, the worker, the newest jobs, the failed runs and the demo date. In demo mode (`DEMO_MODE=true`, the default) the admin page lists every field, and the admin can open any field as a viewer. For a real deployment, run `DEMO_MODE=false bash deploy/gcp/deploy.sh`. The admin then sees only counts and errors, and only their own fields.

## Google sign-in

"Sign in with Google" is off on the cloud until you turn it on once.

1. Run the script. It prints the redirect URI to enter in the Cloud console, explains where to make the OAuth client, then asks for its client ID and secret. It stores them in Secret Manager with a random key for the sign-in cookie:
   ```bash
   bash deploy/gcp/google-login.sh
   ```
2. Deploy again. `deploy.sh` sees the three secrets and turns Google sign-in on. It prints `Google sign-in on` in step 4:
   ```bash
   bash deploy/gcp/deploy.sh
   ```
3. Open the app link, then Login with Google. The button only shows when Google sign-in is on.

While the app's audience in the Cloud console is "Testing", only the Google accounts listed as test users can sign in. Everyone else gets an error from Google. Add the examiners' and the team's accounts there before the exam, or publish the app.

A Cloud Run service can also answer on a second `run.app` address. A Google sign-in started there is moved to the address that `deploy.sh` prints, which is the one registered with Google, so share that one.

To turn Google sign-in off again, deploy without it first, then delete the three secrets. The other way round, a cold start of the running site would fail, because it still reads them:
```bash
GOOGLE_SIGN_IN=off bash deploy/gcp/deploy.sh
for s in google-client-id google-client-secret session-secret-key; do gcloud secrets delete "$s" --quiet; done
```

## Confirmation emails

New users get an email with a link that confirms their address (S9-04). Until they confirm it, they cannot create a field. Users who sign in with Google count as confirmed. On the cloud the emails are off until you turn them on once. The site sends them through Brevo's SMTP relay.

1. Run the script. It asks for the Brevo SMTP login (Brevo, SMTP & API, SMTP tab) and the sender, which must be verified in Brevo. When the `smtp-password` secret exists already, it keeps that key. Otherwise it asks for the key at a hidden prompt. `REPLACE_KEY=1` asks for a new key:
   ```bash
   bash deploy/gcp/email.sh
   ```
2. Deploy again. `deploy.sh` sees the three secrets and prints `Emails on` in step 4:
   ```bash
   bash deploy/gcp/deploy.sh
   ```
3. Register a new account, open the link in the email, and choose Confirm. The note at the top of the page goes away. Look in the spam folder too, because the sender is a `@gmail.com` address.

To turn the emails off again, deploy without them. The secrets can stay, and the next deploy without `EMAIL=off` turns the emails on again:
```bash
EMAIL=off bash deploy/gcp/deploy.sh
```

## Check that it works

```bash
curl https://AGRI-API-URL/api/health
gcloud run services describe agri-sim --region=europe-north1 --format='value(metadata.annotations."run.googleapis.com/ingress")'
curl -sS -o /dev/null -w '%{http_code}\n' https://AGRI-SIM-URL/sim/health
```

The API health check answers `{"status":"ok"}`. The sim service reports `internal` ingress and rejects external requests with `404` at the network layer (even with a Google ID token), while `agri-worker` reaches it through Direct VPC Egress. Then open the app link, register, log in, and reload the page: you must stay logged in, or run `scripts/smoke.sh https://AGRI-API-URL` to verify a full simulation run.

## Secrets

The secrets are in Secret Manager, not in the repo:

| Secret | Used by | Made by |
| :----- | :------ | :------ |
| `database-url` | Migrations and the `agri-db-user` job (connects as `postgres`) | `setup.sh`, with a random database password |
| `database-url-app` | Site, worker, demo seed (connects as `agri_app`) | `setup.sh`, with a random password |
| `app-db-password` | The `agri-db-user` job, which gives `agri_app` this password | `setup.sh`, the same password as in `database-url-app` |
| `jwt-secret-key` | Site, demo seed | `setup.sh`, random |
| `demo-presenter-password`, `demo-farmer-password` | Demo seed | `seed.sh`, typed at a hidden prompt |
| `google-client-id`, `google-client-secret` | Site, for Google sign-in | `google-login.sh`, copied from the OAuth client in the Cloud console (the secret at a hidden prompt) |
| `session-secret-key` | Site: signs the short cookie between the redirect to Google and the callback | `google-login.sh`, random |
| `smtp-username`, `mail-from` | Site: the Brevo SMTP login and the sender of the confirmation emails | `email.sh` |
| `smtp-password` | Site: the Brevo SMTP key | `email.sh` at a hidden prompt, or made by hand before it |
| `copernicus-client-id`, `copernicus-client-secret` | Site, for the Sentinel-2 downloads | `copernicus.sh`, copied from the OAuth client in the Copernicus Data Space (the secret at a hidden prompt) |

Each secret can only be read by the service accounts that use it. The scripts pass secrets through pipes, never as command-line arguments, because gcloud writes every argument to its log files. `gcloud info --format='value(logs.logs_dir)'` shows where they are. Keep it that way when you add a secret.

The DMI API needs no key.

## Sentinel-2 downloads

The satellite indices (S6-37) come from the Copernicus Data Space. Without its OAuth client the site runs as before and shows only the indices that are stored.

1. Sign in at https://shapps.dataspace.copernicus.eu/dashboard/ with a Copernicus Data Space account. Under User settings, OAuth clients, choose Create and copy the client ID and the secret (the secret is shown only once).
2. Store them and deploy again. `deploy.sh` prints `Sentinel-2 downloads on` in step 4:
   ```bash
   bash deploy/gcp/copernicus.sh
   bash deploy/gcp/deploy.sh
   ```

To turn the downloads off again, deploy with `SENTINEL2=off bash deploy/gcp/deploy.sh` before you delete the two secrets; the running site reads them until then.

Locally, put the same two values in `.env` as `COPERNICUS_CLIENT_ID` and `COPERNICUS_CLIENT_SECRET`.

## Health summary LLM

The summary at the top of the overview page (S6-13) can come from a small LLM. Without one, the page shows the template text. The team chose Qwen3.5 2B. [RESULTS.md](apps/api/scripts/summary_bench/RESULTS.md) compares it with LFM and Gemma.

The page never waits for the LLM. It shows a stored LLM text for the same facts, or else the template, and it queues the new facts. The worker then asks the LLM and keeps the text only if it passes the checks in `api.summary.checks`.

`llm.sh` deploys the LLM as the private Cloud Run service `agri-llm`. It runs llama-server on CPU and reads the model file from a Cloud Storage bucket. The first run uploads the file from `~/models`, which is 2 to 3.3 GB. To use a model, or to switch to another one, run one of these:

```bash
bash deploy/gcp/llm.sh qwen
bash deploy/gcp/llm.sh lfm
bash deploy/gcp/llm.sh gemma
```

The service scales to zero, so it costs nothing while nobody opens an overview page. After a cold start, the first summary can take a minute. `deploy.sh` keeps the model that `llm.sh` chose. To show the template text only, deploy with `SUMMARY=off bash deploy/gcp/deploy.sh`.

Locally, put the GGUF files in `~/models`, set `SUMMARY_LLM_MODEL` and `LLM_MODEL_FILE` in `.env` (see `example.env`), and run `docker compose --profile llm up`.

## Security in short

- Each part runs as its own service account with only its own roles. The sim has no roles, uses `--ingress=internal` (unreachable from the public internet), and only the worker may call it via Direct VPC Egress and IAM.
- The LLM service may only read its model bucket, uses `--ingress=internal`, and only the worker may call it via Direct VPC Egress and IAM.
- Only the migrations connect to the database as `postgres`. The site, the worker and the demo seed connect as `agri_app`, which can read and write rows but cannot change tables, create users or install extensions. The `agri-db-user` job in `deploy.sh` keeps its rights up to date after each migration, and sends Postgres only a SCRAM hash of its password, never the password itself.
- The base images are pinned by digest and uv by version, so a build always starts from the same files. Dependabot opens a pull request each month when a base image or a GitHub Action has a new version.
- The database has no authorized networks, accepts only encrypted connections, and has deletion protection.
- Every answer of the site has security headers (`nosniff`, no framing, HSTS, and a Content-Security-Policy: scripts only from the site, map images only from OpenStreetMap and Esri), and no path outside the built web app can be read.
- The API allows no cross-site calls on the cloud, because `CORS_ORIGINS` is empty. `APP_ENV` is not set, so the dev-only database tools refuse to run.
- The images never contain `.env` files, and the API and the sim run as a normal user, not root.

## Saving credits

Cloud SQL and the worker run and cost money all the time, even when nobody uses the app. The site and the sim stop on their own when idle. When you do not need the app for a few days, stop the database and delete the worker:

```bash
gcloud sql instances patch agri-db --activation-policy=NEVER
gcloud run worker-pools delete agri-worker --region=europe-north1
```

To start again, run `gcloud sql instances patch agri-db --activation-policy=ALWAYS`, then `bash deploy/gcp/deploy.sh`, which creates the worker again. Queued jobs wait in the database meanwhile.

## When something fails

- If the build fails with a 403 for a `-compute@developer.gserviceaccount.com` or `@cloudbuild.gserviceaccount.com` account, run `bash deploy/gcp/setup.sh` again. It gives the build account the roles `Storage Object Viewer`, `Artifact Registry Writer` and `Logs Writer`. IAM can take a minute before the roles work.
- If the site or the worker logs `permission denied for table ...`, the app user has no rights on a new table yet. Run the job again: `gcloud run jobs execute agri-db-user --region=europe-north1 --wait`.
- If `--allow-unauthenticated` fails with an organization policy error, the project is in an organization that blocks public services. Use a project in a personal Google account.
- If the site or the worker cannot reach the database, read the logs with `gcloud run services logs read agri-api --region=europe-north1`. The `database-url-app` secret (site and worker) and the `database-url` secret (migrations) must end with `?host=/cloudsql/PROJECT:europe-north1:agri-db`.
- If jobs stay queued, read the worker's logs in the Cloud Run console, under Worker pools, `agri-worker`.
- If the sim logs show that it ran out of memory, raise `--memory` of the sim in `deploy.sh`. Cloud Run keeps APSIM's temporary files in memory.
