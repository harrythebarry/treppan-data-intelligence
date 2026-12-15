# Treppan Data Intelligence

A finance data engine and a four-module web application (Databoards, Data Lens, Datarooms, Evidence Intelligence) for
Fakhruddin Properties. It runs behind Fakhruddin Brain: Brain signs people in and forwards their calls; the engine
owns every figure and every Data Intelligence object. The sample ledger is generated data and is labelled "Sample data"
wherever it is shown.

**Start with `docs/HANDOVER.md`.** It says what was checked, what was not, and what production still needs. All figures
are generated sample data. No model has been called for real in this build.

Architecture and decisions: `docs/ARCHITECTURE.md`. Every route: `docs/API.md`. Operating it: `docs/RUNBOOK.md`. Adding
a data source: `docs/CONFIGURING_A_SOURCE.md`. Build plan: `docs/PLAN.md`.

## Layout

| Folder | What it is |
|---|---|
| `engine/` | The data engine: API (port 8020) and worker, PostgreSQL 17 with pgvector. Python 3.12, uv |
| `web/` | The web application, a Vite app served under `/data/` (dev port 5195) |
| `brain-side/` | What goes into Brain (the forwarder and the integration API) and `devbrain`, which stands in for Brain locally (port 8021) |
| `deploy/` | `compose.yaml` (local stack), Dockerfiles for the web app and devbrain, `k8s/` (kustomize base, `dev` and `prod` overlays, secret template), `argocd/`, `monitoring/`, `scripts/` |
| `.github/workflows/` | `ci.yml` (tests, oracle, web, manifests, image builds); `deploy.yml` (disabled) |
| `docs/` | Handover, architecture, API reference, runbook, configuring a source, contracts, plan |
| `harness/` | How the build agents work |

## Run it

Needs Docker, `uv`, Node 23 and Python 3. On the development machine put Homebrew on the path first
(`export PATH=/opt/homebrew/bin:$PATH`).

```bash
make setup     # writes engine/.env and deploy/.env with generated local credentials (never committed)
make up        # database, object storage, devbrain, migrate + sample ledger, API, worker, web
```

`make up` needs the Docker daemon running. It was not started when these documents were written, so the compose path is
built but not checked here (see `docs/HANDOVER.md`). The container-free loop below was run.

Then open <http://localhost:5195/data/> and choose a seeded person on the development sign-in. Ports: web 5195, API
8020, devbrain 8021, Postgres 5433 (not 5432, which is the Postgres on the machine), MinIO 9100 and 9101.
`make down` stops it; `make logs` shows the API, worker and devbrain.

The development loop without containers (uses the local Postgres database `tdi_dev`):

```bash
make reset-dev   # rebuild tdi_dev; calls the embedding endpoint if one is configured
make api         # 8020
make worker
make devbrain    # 8021
make web         # 5195, proxies /brain to devbrain
make test        # engine, brain-side and web tests (the engine suite takes about ten minutes)
make validate    # render and check the Kubernetes manifests, check the compose file
```

## How the web app is served

`npm run build` in `web/` writes `web/dist` with base `/data/`. In production the static files are served at `/data/` with
`index.html` as the fallback for deep links (`deploy/web/nginx.conf`), on Brain's origin. Brain's gateway routes `/brain/*`
and `/api/*` on that same origin; the web container serves neither. Locally, `deploy/web/nginx.local.conf` proxies `/brain`
to devbrain, and `make web` proxies it through Vite (`VITE_PROXY_TARGET`).

If something else holds port 8021, run devbrain elsewhere: `make devbrain DEVBRAIN_PORT=8031`, with `make api`,
`make worker` and `make web` given the same `DEVBRAIN_PORT`.

## Safety

No real email, WhatsApp message or invitation leaves this repository: delivery ends at the outbox and devbrain's log.
No secret is committed: `engine/.env.example` and `deploy/k8s/secrets/secret.template.yaml` hold names only.

## Test it

| What | Command | From |
|---|---|---|
| Engine | `uv run pytest -q -p no:cacheprovider`, and `uv run ruff check app tests` | `engine/` |
| Brain's side | `uv run pytest -q -p no:cacheprovider` | `brain-side/` |
| Web | `npm run typecheck && npm run lint && npm test && npm run build` | `web/` |
| Manifests | `make validate` | the root |
| Figures against the oracle | `uv run python -m scripts.verify_data` | `engine/` |

The engine tests make their own database, `tdi_test_<pid>`, from the admin connection in `engine/.env`, which must name
an existing local database (`tdi_dev`). One engine test, `test_secrets_are_encrypted_and_never_returned`, fails on a
machine whose PostgreSQL accepts any local password. CI (`.github/workflows/ci.yml`) runs the same suites; it has not
been run on GitHub yet.

Regenerate the API reference after any route change: `cd engine && uv run python -m scripts.write_api_doc`.
