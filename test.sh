#!/usr/bin/env bash
# End-to-end test of the deployed Job Agent. Exits with non-zero code on any failure.
#   ./test.sh                 health, search, database read-back
#   ./test.sh --persistence   also recreates the db container and checks the data survived
set -euo pipefail

BASE_URL="http://127.0.0.1:8080"
TF_DIR="$(cd "$(dirname "$0")/terraform" && pwd)"

pass() { echo "  PASS: $*"; }
fail() { echo "  FAIL: $*" >&2; exit 1; }
json() { python3 -c "import sys, json; d = json.load(sys.stdin); print($1)"; }

wait_for_app() {
  for _ in $(seq 1 30); do
    curl -fs -m 5 "$BASE_URL/health" >/dev/null 2>&1 && return 0
    sleep 2
  done
  fail "app is not healthy at $BASE_URL/health"
}

echo "1. Health: app reaches the database by container name"
wait_for_app
health=$(curl -fs "$BASE_URL/health")
[ "$(echo "$health" | json 'd["db"]')" = "ok" ] || fail "database not reachable: $health"
pass "$health"

echo "2. Search: jobs are found, scored and saved"
resp=$(curl -fs -m 180 -X POST "$BASE_URL/api/search" \
  -H "Content-Type: application/json" \
  -d '{"query": "python engineer", "limit": 5}')
search_id=$(echo "$resp" | json 'd["search_id"]')
count=$(echo "$resp" | json 'len(d["jobs"])')
source=$(echo "$resp" | json 'd["source"]')
[ "$count" -gt 0 ] || fail "no jobs returned (source: $source)"
[ "$(echo "$resp" | json 'all(j["score"] is not None for j in d["jobs"])')" = "True" ] \
  || fail "some jobs have no score"
pass "search #$search_id: $count jobs from '$source', all scored"

echo "3. Database: read the search back"
curl -fs "$BASE_URL/api/searches/$search_id" >/dev/null || fail "search #$search_id not found"
pass "search #$search_id is stored in PostgreSQL"

if [ "${1:-}" = "--persistence" ]; then
  echo "4. Persistence: remove the db container, recreate it with Terraform"
  docker rm -f db >/dev/null
  terraform -chdir="$TF_DIR" apply -auto-approve >/dev/null
  wait_for_app
  curl -fs "$BASE_URL/api/searches/$search_id" >/dev/null \
    || fail "search #$search_id was lost after recreating db"
  pass "search #$search_id survived db re-creation (named volume)"
fi

echo "ALL TESTS PASSED"