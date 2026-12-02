#!/usr/bin/env bash
# Every check, in one command. Exits non-zero if anything fails.
#
#   ./check.sh           backend tests (cached OCR), typecheck, lint, build, browser checks
#   ./check.sh --cold    same, but every document is OCR'd from scratch, as on a fresh deploy
#   ./check.sh --no-browser
#
# The browser checks run against a fresh server on port 8799 with its own throwaway state,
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
python_compiles() { "$PY" -m compileall -q backend/app tools >/dev/null; }
typecheck() { (cd web && npx tsc -b); }
lint() { (cd web && npx oxlint >/tmp/vetted-lint.txt 2>&1; s=$?; tail -3 /tmp/vetted-lint.txt; exit $s); }
build() { (cd web && npx vite build --logLevel warn); }

browser() {
  local state; state=$(mktemp -d -t vetted-e2e)
  [ $COLD = 0 ] && [ -f backend/state/ocr_cache.json ] && cp backend/state/ocr_cache.json "$state/"
  (cd backend && VETTED_STATE_DIR="$state" VETTED_STEP_DELAY=0.12 ANTHROPIC_API_KEY= ANTHROPIC_AUTH_TOKEN= \
    exec .venv/bin/uvicorn app.main:app --port $PORT --log-level warning) &
  local pid=$!
  trap "kill $pid 2>/dev/null; rm -rf '$state'" RETURN
  for _ in $(seq 1 240); do
    curl -sf "http://localhost:$PORT/api/metrics" | grep -q '"cases":27' && break
    sleep 0.5
  done
  (cd web && BASE="http://localhost:$PORT" node e2e/check.mjs)
}

run "Backend: rules, data, API, contracts" backend_tests
run "Python compiles"                      python_compiles
run "Frontend: typecheck"                  typecheck
run "Frontend: lint (errors)"              lint
run "Frontend: production build"           build
[ $BROWSER = 1 ] && run "Browser: every screen and flow in Chrome" browser

printf '\n\033[1m%-44s %6s %6s\033[0m\n' "Check" "Result" "Time"
fail=0
for i in "${!NAMES[@]}"; do
  [ "${STATUS[$i]}" = pass ] && c='\033[32m' || { c='\033[31m'; fail=1; }
  printf "%-44s ${c}%6s\033[0m %5ss\n" "${NAMES[$i]}" "${STATUS[$i]}" "${TIMES[$i]}"
done
exit $fail
