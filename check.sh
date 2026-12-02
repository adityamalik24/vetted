#!/usr/bin/env bash
# Every check, in one command. Exits non-zero if anything fails.
#
#   ./check.sh           backend tests (cached OCR), typecheck, lint, build, browser checks
#   ./check.sh --cold    same, but every document is OCR'd from scratch, as on a fresh deploy
#   ./check.sh --no-browser
#
# The backend tests run twice: on SQLite, and on a throwaway PostgreSQL server (pgserver, in .venv).
# The browser checks run against a fresh server on port 8799 backed by its own throwaway PostgreSQL,
# so a demo running on 8765 is never touched.
set -uo pipefail
cd "$(dirname "$0")"
ROOT=$(pwd)
PY=backend/.venv/bin/python
PORT=8799
COLD=0; BROWSER=1
for a in "$@"; do
  case $a in --cold) COLD=1 ;; --no-browser) BROWSER=0 ;; *) echo "unknown option $a"; exit 2 ;; esac
done

declare -a NAMES=() STATUS=() TIMES=()
run() { # run <name> <command...>
  local name=$1; shift
  printf '\n\033[1m▶ %s\033[0m\n' "$name"
  local t0=$SECONDS
  if "$@"; then STATUS+=("pass"); else STATUS+=("FAIL"); fi
  NAMES+=("$name"); TIMES+=($((SECONDS - t0)))
}

backend_tests() {
  (cd backend && VETTED_COLD_OCR=$COLD .venv/bin/python -m pytest -q -p no:warnings tests)
}
backend_tests_pg() {
  (cd backend && VETTED_TEST_PG=1 VETTED_COLD_OCR=$COLD .venv/bin/python -m pytest -q -p no:warnings tests)
}
python_compiles() { "$PY" -m compileall -q backend/app tools >/dev/null; }
typecheck() { (cd web && npx tsc -b); }
lint() { (cd web && npx oxlint --deny-warnings); }
build() { (cd web && npx vite build --logLevel warn); }

browser() {
  local state; state=$(mktemp -d -t vetted-e2e)
  [ $COLD = 0 ] && [ -f backend/state/ocr_cache.json ] && cp backend/state/ocr_cache.json "$state/"
  local url; url=$(cd backend && .venv/bin/python devdb.py start "$state/pg") || return 1
  (cd backend && DATABASE_URL="$url" VETTED_STATE_DIR="$state" VETTED_STEP_DELAY=0.12 GEMINI_API_KEY= GOOGLE_API_KEY= \
    exec .venv/bin/uvicorn app.main:app --port $PORT --log-level warning) &
  local pid=$!
  trap "kill $pid 2>/dev/null; wait $pid 2>/dev/null; (cd backend && .venv/bin/python devdb.py stop '$state/pg'); rm -rf '$state'" RETURN
  for _ in $(seq 1 240); do
    curl -sf "http://localhost:$PORT/api/metrics" | grep -q '"cases":55' && break
    sleep 0.5
  done
  (cd web && BASE="http://localhost:$PORT" node e2e/check.mjs)
}

run "Backend on SQLite: rules, data, API"   backend_tests
run "Backend on PostgreSQL: the same tests"  backend_tests_pg
run "Python compiles"                      python_compiles
run "Frontend: typecheck"                  typecheck
run "Frontend: lint (no warnings)"         lint
run "Frontend: production build"           build
[ $BROWSER = 1 ] && run "Browser (PostgreSQL): every screen, flow" browser

printf '\n\033[1m%-44s %6s %6s\033[0m\n' "Check" "Result" "Time"
fail=0
for i in "${!NAMES[@]}"; do
  [ "${STATUS[$i]}" = pass ] && c='\033[32m' || { c='\033[31m'; fail=1; }
  printf "%-44s ${c}%6s\033[0m %5ss\n" "${NAMES[$i]}" "${STATUS[$i]}" "${TIMES[$i]}"
done
exit $fail
