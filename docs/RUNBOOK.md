# Runbook

How to install, upgrade and operate the data engine on Brain's cluster. Nothing here has been run against a cluster:
the manifests are rendered and checked (`make validate`), not applied. Treat the first install as a rehearsal.

Names used below: namespace `data-intelligence` (prod) or `data-intelligence-dev`; workloads `engine-api`,
`engine-worker`, `postgres`; Job `engine-migrate`; CronJobs `scheduled-load` and `db-backup`; Secret `tdi-secrets`;
ConfigMap `engine-config`.

## Install

1. **Confirm the names the NetworkPolicy assumes** (`deploy/k8s/base/networkpolicy.yaml`): Brain's backend is
   `apps` / `app.kubernetes.io/name=backend` on port 8012; the model gateway is `apps` / `litellm` on 4000; object storage
   is `storage` / `minio` on 9000; Prometheus runs in `monitoring`. Patch the overlay if the cluster differs. The engine
   has no Ingress by design.
2. **Create the Secret `tdi-secrets`** from `deploy/k8s/secrets/secret.template.yaml` (names only, every value empty).
   Use a SealedSecret like Brain's. Generate: the three database role passwords and URLs (database `brain_data`),
   `BACKUP_DATABASE_URL` (plain libpq URL), `BRAIN_SERVICE_TOKEN`, `INTEGRATION_SECRET_KEY` (a Fernet key), the object
   storage keys (read only by the backup CronJob) and `MODEL_API_KEY`. `BRAIN_TOKEN_PUBLIC_KEY` and `INTERNAL_TOKEN_PUBLIC_KEY` are the public halves from
   "Rotate the key pair". Never put a value in the template or in git.
3. **Set the config** in `deploy/k8s/base/kustomization.yaml` (the `engine-config` literals). The engine refuses to start
   with `APP_ENV=production` unless all of these hold (`start_refusals` in `engine/app/config.py`):
   `AUTH_MODE=brain`; a public key (`BRAIN_TOKEN_PUBLIC_KEY` from the Secret); `MODEL_PROVIDER=openai`;
   `MODEL_GATEWAY_URL` with `MODEL_BASE_URL` on the same origin; a named local model in `MODEL_CHAT` (the literal is a
   placeholder: set the real name); `BRAIN_INTEGRATION_URL` (not devbrain); `ALLOWED_HOSTS` naming real hosts (probes send
   `Host: engine`, Brain calls `engine.<namespace>.svc`); `CONNECTOR_ROOT` (the mounted folder `/var/lib/tdi/connectors`);
   and a pinned key in `CONNECTOR_HOST_KEYS` for every host in `CONNECTOR_ALLOWED_HOSTS` (both empty by default).
4. **Set the image tag** in `deploy/k8s/overlays/prod/kustomization.yaml` to the released git SHA.
5. **Apply the Argo CD Application** `deploy/argocd/application.yaml`. Sync is manual until the first release has been
   watched. The Argo sync runs the `engine-migrate` Job first (PreSync), then the Deployments.
6. **Create the buckets** `tdi-data` and `tdi-backups` in object storage.
7. **Wire Brain's side** following `brain-side/WIRING.md` (forwarder, integration API, permissions, key pair).
8. **First load:** `MODE=k8s NAMESPACE=data-intelligence deploy/scripts/scheduled_load.sh`, then check the API's
   `/api/v1/health/ready` from Brain's backend pod.

Without Argo CD (a dev cluster): `kubectl apply -k deploy/k8s/overlays/dev` is NOT enough on its own, because the
migration must finish before the new code starts. Apply the Job alone first (see Release order).

## Release order

Migration before rollout, always. A release's code may read tables its migration creates.

1. Build and push the engine image (the disabled `deploy.yml` shows the steps).
2. Set `newTag` in the overlay and commit.
3. Run the migration: in Argo CD the sync runs `engine-migrate` as a PreSync hook; by hand,
   `kubectl -n <ns> delete job engine-migrate --ignore-not-found && kubectl -n <ns> apply -f <the rendered Job>` and
   `kubectl -n <ns> wait --for=condition=complete job/engine-migrate --timeout=900s`. If it fails, stop: the old
   Deployments keep serving; read `kubectl logs job/engine-migrate`.
4. Roll the Deployments. The API rolls with `maxUnavailable: 0` and a PodDisruptionBudget; the worker is recreated
   (running jobs finish within 120 seconds or are re-claimed by lease).
5. Check `/api/v1/health/ready` and the alert page.

Migrations of a filled revision are frozen once production exists: fix forward with a new revision.

## Enabling the release workflow

`.github/workflows/deploy.yml` is disabled (`if: false`, manual trigger only). To enable: add registry and cluster
credentials as repository secrets, remove the `if: false` lines, restrict who may run it, and keep the order above.

## Rotate the key pair

Brain signs person tokens with an Ed25519 private key; the engine holds only the public key.

1. Generate a new pair on Brain's side (`brain-side/WIRING.md` has the command). Keep the old private key.
2. Put the new public key in `tdi-secrets` as `BRAIN_TOKEN_PUBLIC_KEY`. If the engine supports two keys during
   the overlap, list both; otherwise accept a short window of 401s (tokens live 60 seconds).
3. Restart the engine: `kubectl -n data-intelligence rollout restart deploy/engine-api deploy/engine-worker`. A Secret
   change does not roll pods by itself.
4. Switch Brain to sign with the new private key and restart Brain's backend.
5. Remove the old key. Confirm a signed-in request returns 200 and an old-key token returns 401.

Rotate the integration secret (`BRAIN_SERVICE_TOKEN`) the same way on both sides. Rotating `INTEGRATION_SECRET_KEY`
makes the connector portal's stored passwords unreadable: re-enter them.

## Backups and restore

`db-backup` runs at 01:30 Asia/Dubai: `pg_dump` (custom format), checked with `pg_restore --list`, copied to
`tdi-backups/brain_data/<UTC stamp>.dump`; the newest 14 are kept. Run one now: `kubectl -n <ns> create job
db-backup-now --from=cronjob/db-backup`.

**Restore drill (monthly, and after any change to backups):** `deploy/scripts/restore_drill.sh` restores the latest
backup into a scratch database named `tdi_test_restore_*` (it refuses any other name) and runs the data oracle
(`python -m scripts.verify_data`) against it. It never touches the live database.

**Restore for real:**
1. Scale the writers down: `kubectl -n <ns> scale deploy/engine-api deploy/engine-worker --replicas=0`.
2. Suspend the CronJobs: `kubectl -n <ns> patch cronjob scheduled-load -p '{"spec":{"suspend":true}}'`.
3. Fetch the dump with `mc cp`, then in the postgres pod (`kubectl exec`): create an empty database, enable
   `vector`, `pg_restore --no-owner --exit-on-error -d <db> <dump>`, then `vacuumdb --analyze-only <db>`: a restored
   database has no planner statistics, and until it has, the first figures run into the time limit. Do this into a new database first, check it, then
   swap names; never restore over the live database in place.
4. Run the migration Job (it is a no-op when the dump is current), scale up, un-suspend, check `/health/ready`.
5. Loads that landed after the backup are re-imported by the next scheduled load; people are not re-told a change
   (the engine tells only when two loads agree).

## A failed load

Alert `TdiScheduledLoadFailed` or `TdiScheduledLoadMissing`; or a control alert `TdiControlFailed`.

1. `kubectl -n <ns> get jobs -l app.kubernetes.io/name=scheduled-load` then `kubectl logs job/<name>`.
2. Typical causes: the landed folder is incomplete or mis-dated (fix the source and re-run); the database is
   unreachable (see NetworkPolicy and `postgres`); a control failed (the load is held, not published, and the engine
   reports which control). A failed control is a data finding, not an outage: tell the finance owner, do not bypass it.
3. Re-run: `MODE=k8s NAMESPACE=<ns> deploy/scripts/scheduled_load.sh`. The import is idempotent per dated folder.
4. Nobody is told a change on the basis of one load. If a bad load was published, publish the previous load again from
   the Data admin page (sources) with a reason; this is audited.

## The job queue is old

`TdiJobQueueOld`: the worker is down or stuck. `kubectl -n <ns> get pods -l app.kubernetes.io/name=engine-worker`, read
its logs (events `worker_poll_failed`, `schedule_failed`), restart it. Jobs are claimed with a lease, so nothing is
lost.

## The API is down

`TdiApiDown` or `TdiErrorRateHigh`. `kubectl -n <ns> get pods,events`; the readiness probe is
`/api/v1/health/ready` (needs the database and a published load; the probe sends `Host: engine`, which must be in `ALLOWED_HOSTS`). Check the database pod and its volume first, then the
last release (roll back by reverting the tag commit; migrations are forward-only, so a rollback of code is safe only
when the new migration was additive).

## Switch a screen off after a suspected access leak

Brain owns the switch so no engine release is needed.
1. In Brain's configuration turn off the forwarded routes for the affected module (the forwarder reads the
   list of routes the engine publishes; `brain-side/WIRING.md` names the setting). The module's screen then shows
   "unavailable".
2. If the leak is the engine's, block all access while you investigate:
   `kubectl -n <ns> scale deploy/engine-api --replicas=0` (the app shows `data_unavailable`; nothing is lost).
3. Find who saw what from the audit: every read of a figure records the actor, scope and load, every write the
   before and after (see "Where logs and audit are").
4. Fix, add the test that would have caught it, release, and only then restore the route.
No figure is placed in a task, notification, title or log, so nothing outside the engine needs recalling.

## Monitoring

The engine must expose, and the alerts in `deploy/monitoring/alerts.yaml` rely on:

| What | Where | Used by |
|---|---|---|
| Prometheus `GET /metrics` on the API port (8020), reachable by Prometheus only (NetworkPolicy). Exists | kernel | scrape |
| `tdi_database_up` (1 when the database answered) | kernel | database alert |
| `tdi_http_requests_total{status}` | kernel | error rate |
| `tdi_load_last_run_ok`, `tdi_load_last_success_timestamp_seconds` | kernel / loads | scheduled load alerts |
| `tdi_controls_failed` | kernel / loads | control alert |
| `tdi_job_queue_oldest_age_seconds` | kernel / jobs | queue age |
| Structured JSON logs to stdout with a request id on every line, and no figure in any field | kernel | logs |
| `GET /api/v1/health/live` and `/health/ready` | exists today | probes |

Scrape config: `deploy/monitoring/prometheus-scrape.yaml`. Alerts: API down, database down, scheduled load failed or missing, control
failed, job queue age, error rate. `/health/ready` has no endpoint labels; probes are enough for pod state.

## Known limits

- **One API replica.** The kernel's person-token replay cache (`jti`) is per process. With two API pods a token could be
  replayed once on each, so `engine-api` runs one replica in the base and both overlays, and the PodDisruptionBudget
  allows one pod to be unavailable so a node drain is not blocked. A restart or rollout therefore means a few seconds of
  `data_unavailable` (the rollout starts the new pod before stopping the old one). Raise the replica count, and restore
  `minAvailable: 1`, only after the cache moves to the database.

## Where logs and audit are

- **Logs:** each pod's stdout (`kubectl logs`); the cluster's log collector keeps them. Lines are JSON with an event
  name and a request id; none holds a figure or a secret.
- **Audit:** in the database, written in the same transaction as each change: actor, action, object, before, after,
  reason, scope, load. Read it from the Data admin page, or in the database with the admin role. It is never deleted.
- **Outbox:** `di.outbox` holds events waiting for Brain to claim; Brain's delivery log shows what was sent.
- **Backups:** `tdi-backups/brain_data/` in object storage.

## Local stack

The stack runs the real sign-in path: `AUTH_MODE=brain`, the engine reading devbrain's `public.pem` from a shared volume.
`make setup && make up` (see `README.md`). Local credentials are generated into `deploy/.env` and `engine/.env`, both
git-ignored. The local database is in the compose volume `pgdata`; `make down` keeps it, `docker compose -f
deploy/compose.yaml down -v` deletes it.
