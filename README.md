# Treppan Data Intelligence

A finance data engine and a four-module web application (Databoards, Data Lens, Datarooms, Evidence Intelligence) for
Fakhruddin Properties. It runs behind Fakhruddin Brain: Brain signs people in and forwards their calls; the engine
owns every figure and every Data Intelligence object. The sample ledger is generated data and is labelled "Sample data"
wherever it is shown.

Architecture and decisions: `docs/ARCHITECTURE.md`. Build plan: `docs/PLAN.md`. Operating it: `docs/RUNBOOK.md`.

## Layout

| Folder | What it is |
|---|---|
| `engine/` | The data engine: API (port 8020) and worker, PostgreSQL 17 with pgvector. Python 3.12, uv |
| `web/` | The web application, a Vite app served under `/data/` (dev port 5195) |
| `brain-side/` | What goes into Brain (the forwarder and the integration API) and `devbrain`, which stands in for Brain locally (port 8021) |
| `deploy/` | `compose.yaml` (local stack), Dockerfiles for the web app and devbrain, `k8s/` (kustomize base, `dev` and `prod` overlays, secret template), `argocd/`, `monitoring/`, `scripts/` |
| `.github/workflows/` | `ci.yml` (tests, oracle, web, manifests, image builds); `deploy.yml` (disabled) |
| `docs/` | Architecture, plan, runbook, contracts |
| `harness/` | How the build agents work |

## Run it

Needs Docker, `uv`, Node 23 and Python 3. On the development machine put Homebrew on the path first
(`export PATH=/opt/homebrew/bin:$PATH`).

```bash
make setup     # writes engine/.env and deploy/.env with generated local credentials (never committed)
make up        # database, object storage, devbrain, migrate + sample ledger, API, worker, web
```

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
make test        # engine, brain-side and web tests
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
