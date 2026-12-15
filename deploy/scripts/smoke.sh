#!/usr/bin/env bash
# Is the stack alive? Signs in as a seeded person, reads one figure, makes and removes one board, and finds both in the
# audit. No model is called, nothing is sent to anybody, no secret is read or printed.
#
#   SMOKE_URL=http://localhost:5195 bash deploy/scripts/smoke.sh   a stack that is already running (with devbrain)
#   bash deploy/scripts/smoke.sh                                   where Docker runs: `make up`, then the same
#                                                                  otherwise: a lane of its own from nothing, dropped after
# Production has no devbrain to sign in with: there, use docs/RUNBOOK.md.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

LANE="${SMOKE_LANE:-acceptance}"
PY=engine/.venv/bin/python
STARTED=()
LOGS=""

tree() { local c; for c in $(pgrep -P "$1" || true); do tree "$c"; done; echo "$1"; }
finish() {
  local code=$?
  if [ -n "$LOGS" ]; then
    for pid in "${STARTED[@]:-}"; do [ -n "$pid" ] && kill $(tree "$pid") 2>/dev/null || true; done
    sleep 2
    "$PY" harness/scripts/lane.py drop "$LANE" </dev/null >/dev/null 2>&1 || echo "The lane's database was not dropped."
    if [ "$code" -eq 0 ]; then rm -rf "$LOGS"; else echo "Logs: $LOGS"; fi
  fi
  exit "$code"
}

answers() { curl -fsS -o /dev/null --max-time 3 "$1" 2>/dev/null; }
wait_for() {
  for _ in $(seq 1 120); do answers "$1" && return 0; sleep 1; done
  echo "FAIL  $2 does not answer at $1"; exit 1
}

if [ -n "${SMOKE_URL:-}" ]; then
  URL="${SMOKE_URL%/}"
elif docker info >/dev/null 2>&1; then
  make up
  URL=http://localhost:5195
else
  [ "$LANE" != e2e ] || { echo "The lane e2e is the one people look at: choose another with SMOKE_LANE."; exit 2; }
  ports="$("$PY" harness/scripts/lane.py ports "$LANE")"
  port() { sed -n "s/.*$1=\([0-9]*\).*/\1/p" <<<"$ports"; }
  URL="http://127.0.0.1:$(port devbrain)"
  if answers "$URL/health"; then echo "The lane $LANE is in use. Set SMOKE_URL=$URL to check it, or SMOKE_LANE to use another."; exit 2; fi
  echo "Docker does not run here: making the lane $LANE from nothing (about a minute)"
  LOGS="$(mktemp -d)"
  trap finish EXIT
  "$PY" harness/scripts/lane.py create "$LANE" </dev/null >"$LOGS/create.log" 2>&1
  for part in devbrain engine worker; do
    "$PY" harness/scripts/lane.py "$part" "$LANE" </dev/null >"$LOGS/$part.log" 2>&1 &
    STARTED+=($!)
  done
  wait_for "http://127.0.0.1:$(port engine)/api/v1/health/live" "The engine"
  wait_for "$URL/health" "devbrain"
fi

SMOKE_AT="$URL" python3 - <<'PY'
import json, os, sys, urllib.error, urllib.request, uuid

base, api = os.environ["SMOKE_AT"], "/brain/data/v1"


def call(method, path, token=None, body=None, **headers):
    ask = urllib.request.Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **headers})
    if token:
        ask.add_header("Authorization", f"Bearer {token}")
    if method != "GET":
        ask.add_header("Idempotency-Key", str(uuid.uuid4()))
    try:
        with urllib.request.urlopen(ask, timeout=60) as answer:
            raw, status = answer.read(), answer.status
    except urllib.error.HTTPError as error:
        raw, status = error.read(), error.code
    return status, json.loads(raw) if raw[:1] in (b"{", b"[") else {}


def check(name, ok, seen):
    print(f"{'ok   ' if ok else 'FAIL '} {name}: {seen}")
    if not ok:
        sys.exit(1)


status, said = call("POST", "/brain/dev/sign-in", body={"person": "rania"})
check("signed in", status == 200 and "access_token" in said, f"as the seeded CFO ({status})")
token = said["access_token"]

status, _ = call("GET", f"{api}/figures?kpi=CASH_BALANCE")
check("closed without a sign-in", status == 401, status)

status, figure = call("GET", f"{api}/figures?kpi=CASH_BALANCE&slice=Group", token)
check("one figure read", status == 200 and isinstance(figure.get("value"), (int, float)),
      f"cash, load of {figure.get('load', {}).get('label', 'none')} ({status})")

status, board = call("POST", f"{api}/boards", token, {"title": "Smoke check"})
check("one write", status == 201, f"a board was made ({status})")
status, _ = call("DELETE", f"{api}/boards/{board['id']}", token, **{"If-Match": str(board["version"])})
check("and removed", status in (200, 204), status)

status, audit = call("GET", f"{api}/audit?limit=50", token)
done = [e.get("action") for e in audit.get("items", []) if board["id"] in json.dumps(e)]
check("its audit entries", status == 200 and len(done) >= 2, ", ".join(done) or f"none ({status})")
PY
echo "Smoke check passed at $URL"
