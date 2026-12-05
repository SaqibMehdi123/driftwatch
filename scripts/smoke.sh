#!/usr/bin/env bash
# Live smoke test: real API server + worker processes on one database,
# driven end-to-end over HTTP + CLI. Verifies the production startup path.
set -euo pipefail
cd "$(dirname "$0")/.."

SMOKE_DB="$(mktemp -u /tmp/driftwatch-smoke-XXXXXX).db"
export DW_DATABASE_URL="sqlite+aiosqlite:///${SMOKE_DB}"
export DW_ENV=local
export DW_LOG_LEVEL=WARNING
export DW_ADMIN_API_KEY=smoke-admin
export DW_API_PORT=8091
export DW_SECRET_KEY=smoke-secret
API="http://127.0.0.1:8091"
ADMIN="X-Admin-Key: smoke-admin"
ORG_SLUG="smoke-$(date +%s)"

cleanup() {
  [[ -n "${WORKER_PID:-}" ]] && kill "$WORKER_PID" 2>/dev/null || true
  [[ -n "${SERVER_PID:-}" ]] && kill "$SERVER_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT

echo "==> boot API server + worker"
python3 -m driftwatch serve & SERVER_PID=$!
sleep 2.5
python3 -m driftwatch worker & WORKER_PID=$!
sleep 1.5

echo "==> health"
curl -sf "$API/health" | grep -q '"ok"'

echo "==> create org"
ORG=$(curl -sf -X POST "$API/api/v1/orgs" -H "$ADMIN" \
  -H 'Content-Type: application/json' \
  -d "{\"name\": \"Smoke\", \"slug\": \"$ORG_SLUG\", \"plan\": \"team\"}")
TOKEN=$(echo "$ORG" | python3 -c 'import json,sys; print(json.load(sys.stdin)["api_token"])')
ORG_ID=$(echo "$ORG" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
AUTH="Authorization: Bearer $TOKEN"
echo "    org=$ORG_ID"

echo "==> ingest local skills via CLI (same DB)"
python3 -m driftwatch init --local-dir ./examples/skills --org "$ORG_SLUG"

echo "==> draft + approve suites via API"
SKILL_IDS=$(curl -sf "$API/api/v1/skills" -H "$AUTH" | \
  python3 -c 'import json,sys; print(" ".join(s["id"] for s in json.load(sys.stdin)["skills"]))')
for SKILL in $SKILL_IDS; do
  SUITE=$(curl -sf -X POST "$API/api/v1/skills/$SKILL/suite" -H "$AUTH" \
    -H 'Content-Type: application/json' -d '{}' | \
    python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
  curl -sf -X POST "$API/api/v1/suites/$SUITE/approve" -H "$AUTH" \
    -H 'Content-Type: application/json' -d '{"approved_by": "smoke"}' > /dev/null
done
echo "    approved 2 suites"

echo "==> wait for worker to run baselines"
for i in $(seq 1 40); do
  QUEUED=$(curl -sf "$API/api/v1/admin/stats" -H "$ADMIN" | \
    python3 -c 'import json,sys; print(json.load(sys.stdin)["jobs_queued"])')
  [[ "$QUEUED" == "0" ]] && break
  sleep 0.5
done
RUNS=$(curl -sf "$API/api/v1/runs" -H "$AUTH" | \
  python3 -c 'import json,sys; d=json.load(sys.stdin); print(sum(1 for r in d["runs"] if r["status"]=="succeeded"))')
echo "    succeeded runs: $RUNS"
[[ "$RUNS" == "2" ]] || { echo "FAIL: expected 2 baseline runs"; exit 1; }

echo "==> simulate a drifted release (model behaves degraded)"
export DW_MOCK_DEGRADED_MODELS=claude-5-0
kill "$WORKER_PID" 2>/dev/null || true
sleep 0.5
python3 -m driftwatch worker & WORKER_PID=$!
curl -sf -X POST "$API/api/v1/watch/simulate-release" -H "$ADMIN" \
  -H 'Content-Type: application/json' \
  -d '{"provider": "anthropic", "model_id": "claude-5-0", "version": "smoke-1"}' > /dev/null

echo "==> wait for update runs -> drift -> reports"
for i in $(seq 1 60); do
  REPORTS=$(curl -sf "$API/api/v1/reports" -H "$AUTH" | \
    python3 -c 'import json,sys; print(json.load(sys.stdin)["total"])')
  [[ "$REPORTS" == "2" ]] && break
  sleep 0.5
done

echo "==> verify drift verdicts"
VERDICTS=$(curl -sf "$API/api/v1/drift?verdict=major" -H "$AUTH" | \
  python3 -c 'import json,sys; print(json.load(sys.stdin)["total"])')
echo "    major drift verdicts: $VERDICTS"
[[ "$VERDICTS" == "2" ]] || { echo "FAIL: expected 2 major verdicts"; exit 1; }

REPORT_ID=$(curl -sf "$API/api/v1/reports" -H "$AUTH" | \
  python3 -c 'import json,sys; print(json.load(sys.stdin)["reports"][0]["id"])')
curl -sf "$API/api/v1/reports/$REPORT_ID/badge.svg" -H "$AUTH" | grep -q "<svg"
echo "    badge svg OK"

MATRIX_BADGES=$(curl -sf "$API/api/v1/matrix" -H "$AUTH" | \
  python3 -c 'import json,sys; d=json.load(sys.stdin); print(sum(1 for s in d["skills"] for m in s["models"] if m["badge"]=="fail"))')
echo "    matrix fail badges: $MATRIX_BADGES"
[[ "$MATRIX_BADGES" == "2" ]] || { echo "FAIL: expected 2 fail badges"; exit 1; }

echo "==> metrics endpoint"
curl -sf "$API/metrics" | grep -q "driftwatch_orgs 1"

echo
echo "SMOKE TEST PASSED"
