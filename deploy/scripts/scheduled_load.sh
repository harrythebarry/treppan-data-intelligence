#!/bin/sh
# Run the scheduled load: land the newest dated folder, import it, publish the semantic context.
# In the cluster the same command is the CronJob `scheduled-load` (deploy/k8s/base/cronjobs.yaml); this script is the
# manual and local path.
#   MODE=compose (default)  run in the local stack          ./scheduled_load.sh
#   MODE=k8s                start a Job from the CronJob    NAMESPACE=... ./scheduled_load.sh
# A change is told to people only when two loads agree; the engine decides that, not this script.
set -eu
MODE="${MODE:-compose}"
case "$MODE" in
  compose)
    cd "$(dirname "$0")/.."
    docker compose -f compose.yaml --env-file .env run --rm --no-deps migrate python -m app.cli import-data
    ;;
  k8s)
    : "${NAMESPACE:?set NAMESPACE}"
    JOB="scheduled-load-manual-$(date -u +%Y%m%d%H%M%S)"
    kubectl -n "$NAMESPACE" create job "$JOB" --from=cronjob/scheduled-load
    kubectl -n "$NAMESPACE" wait --for=condition=complete --timeout=1800s "job/$JOB"
    kubectl -n "$NAMESPACE" logs "job/$JOB" --tail=50
    ;;
  *) echo "MODE must be compose or k8s" >&2; exit 2;;
esac
