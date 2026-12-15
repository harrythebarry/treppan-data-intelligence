---
id: ops
title: Deploy, CI and operations
wave: 1
model: sonnet
depends_on: []
owns:
  - deploy/**
  - .github/**
  - Makefile
  - engine/Makefile
  - engine/Dockerfile
  - engine/.dockerignore
  - engine/.env.example
  - engine/compose.yaml
  - docs/RUNBOOK.md
  - README.md
budget:
  tool_calls: 200
  tokens: 450000
acceptance:
  - docker compose -f deploy/compose.yaml config -q
  - PATH=/opt/homebrew/bin:$PATH python3 deploy/scripts/validate_manifests.py
---

# Brief

Everything needed to run this locally in one command and to install it on the Brain cluster. Spec:
`docs/ARCHITECTURE.md` sections 1, 9 and 10; the execution plan's milestone P1 ("sign-on, access, scheduled loads,
backups, monitoring"). The pieces that must exist are listed in the Brain repo's
`docs/data-intelligence-integration-plan.md`, section 14. How Brain deploys today: `/Users/palivelasrihari/FakhruddinAI/deploy/`
and `.github/workflows/` (read for conventions: kustomize, Argo CD, sealed secrets).

## Deliver

1. **Images:** `engine/Dockerfile` hardened (non-root, read-only root file system with named writable volumes for the
   PDF browser's profile and the chart cache, no build tools in the final stage, a health check) and
   `engine/.dockerignore` so no `.env`, data, exports or tests enter the image. `deploy/web.Dockerfile` for the static
   app. `deploy/devbrain.Dockerfile` for local and CI only.
2. **Local stack:** `deploy/compose.yaml`: PostgreSQL 17 with pgvector, MinIO, engine API, worker, devbrain, web. One
   command from nothing to a signed-in app on the sample ledger. Remove `engine/compose.yaml` once replaced.
3. **Makefiles:** root `Makefile` (`setup`, `up`, `down`, `test`, `api`, `worker`, `devbrain`, `web`, `reset-dev`) and
   `engine/Makefile` kept working, with the API on 8020.
4. **Kubernetes (`deploy/k8s/`, kustomize base plus `dev` and `prod` overlays):** two Deployments (API, worker) from one
   image; an internal Service, no Ingress; a migration Job that runs before a rollout; a CronJob for the scheduled load;
   a CronJob backup of the database to object storage and a documented restore; a NetworkPolicy that lets only Brain's
   backend reach the engine and lets the engine reach only its database, object storage, Brain's integration API and the
   model gateway; config and a **template** for secrets (names only: database URLs, the token public key, the Brain
   service token, the integration secret key, object storage keys, the gateway key); resource requests and limits;
   probes; a PodDisruptionBudget; an Argo CD Application manifest. The Postgres pod on the pgvector image with a
   persistent volume.
5. **CI (`.github/workflows/`):** on every push and pull request: engine tests and the data oracle against a pgvector
   service container; `brain-side` tests; web type check, lint, tests and build; manifests validated. Images build only
   after tests pass. No workflow deploys to a real cluster yet; leave that as a documented, disabled job.
6. **`deploy/scripts/`:** `validate_manifests.py` (renders each overlay and checks it parses and that no Secret holds a
   value); `backup.sh` and `restore_drill.sh` (restore the latest backup into a scratch database and run the oracle);
   `scheduled_load.sh`.
7. **Monitoring:** say what the engine must expose (a Prometheus `/metrics`, structured logs with a request id, probes)
   and add the scrape config and alert rules for: API down, a scheduled load failed, a control failed, job queue age,
   error rate. If the engine lacks an endpoint you need, list it under REQUESTS; do not edit engine code.
8. **`docs/RUNBOOK.md`:** install, upgrade, release order (migration before rollout), rotate the key pair, restore,
   a failed load, switching a screen off after a suspected access leak, where logs and audit are. **`README.md`** at the
   root: what this is, the layout, how to run it.
9. **`engine/.env.example`:** every setting with a comment and no value.

## Constraints
- You cannot reach a cluster. Validate by rendering. Say plainly in your report what was rendered and what was run.
- Build an image only if the Docker daemon is already running and the build is quick; never block on it.
- Other agents are adding processes and settings this wave (`kernel`: settings and `/internal` routes;
  `brain-bridge`: devbrain on 8021 at `brain-side/devbrain`; `web-shell`: `web/` built with `npm run build`). Write to
  the architecture; the orchestrator reconciles names at the gate.
- No secret values anywhere. No real registry pushes.
