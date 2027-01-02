#!/usr/bin/env bash
# Local opt-in Synergy contributor check. Never source this file.
set +x
set -euo pipefail
umask 077
case "${1:-3}" in
  3|4) units="${1:-3}" ;;
  *) echo "Use 3 or 4 as the offered quantity." >&2; exit 2 ;;
esac
live=''
watch=''
if [[ "${2:-}" == --check-lifecycle ]]; then
  watch=lifecycle
elif [[ "${2:-}" == --live-public-terms ]]; then
  live=deepseek-public-terms
elif [[ "${2:-}" == --live-discovery ]]; then
  live=purpose-deepseek
elif [[ "${2:-}" == --live-sources ]]; then
  live=watch-deepseek
  watch=yes
elif [[ "${2:-}" == --check-sources ]]; then
  watch=yes
elif [[ -n "${2:-}" ]]; then
  echo 'Unknown test option' >&2
  exit 2
fi
cd "$(dirname "$0")/../backend"
test -x .venv/bin/python && test -f ../frontend/node_modules/vite/bin/vite.js || {
  echo "Install the locked Core and frontend dependencies first." >&2
  exit 2
}
for command in python3 node initdb pg_ctl psql; do command -v "$command" >/dev/null; done
python3 -c 'import playwright.sync_api'
if [ -z "${CHROMIUM_BIN:-}" ]; then
  CHROMIUM_BIN=$(python3 - <<'PYTHON'
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    print(p.chromium.executable_path)
PYTHON
)
fi
test -x "$CHROMIUM_BIN" || {
  echo "Install Playwright Chromium or provide CHROMIUM_BIN." >&2
  exit 2
}
test "$(id -u)" != 0
test -z "${BASE_URL:-}"
unset PGDATABASE PGSERVICE PGSERVICEFILE PGPASSFILE PGOPTIONS PGHOSTADDR PGPASSWORD
export RUN="$(mktemp -d)"
echo "Local synthetic outputs in $RUN"
pg=$(mktemp -d)
export PGDATA="$pg/db" PGUSER="$(id -un)" PGHOST=127.0.0.1
PGPORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
export PGPORT
python3 -c 'import secrets; print(secrets.token_hex(28))' >"$pg/pw"
initdb --encoding=UTF8 --auth=scram-sha-256 --pwfile="$pg/pw" -D "$PGDATA" >"$pg/init.log"
export PGPASSWORD="$(cat "$pg/pw")"
pg_ctl -D "$PGDATA" -l "$pg/server.log" -o "-c listen_addresses=127.0.0.1 -c unix_socket_directories='' -p $PGPORT -c jit=off" -w start
trap 'pg_ctl -D "$PGDATA" -m fast -w stop; echo "Discard temporary cluster after review: $pg"' EXIT
test "$(psql -XAt -d postgres -c 'SHOW data_directory')" = "$PGDATA"
if [[ "$watch" == lifecycle ]]; then
  cases=(tests/contract/test_synergy_signed_optional_install.py -k watch-life)
elif [[ -n "$watch" && -z "$live" ]]; then
  cases=(tests/contract/test_synergy_signed_optional_install.py tests/test_synergy_discovery.py
    -k 'watch- or test_synergy_discovery')
elif [[ -n "$watch" ]]; then
  cases=(tests/contract/test_synergy_signed_optional_install.py -k 'watch- and not watch-life')
elif [[ "$live" == purpose-deepseek ]]; then
  cases=(tests/contract/test_synergy_signed_optional_install.py -k discover-)
elif [[ -n "$live" ]]; then
  cases=(tests/contract/test_synergy_signed_optional_install.py -k public-terms)
else
  cases=(tests/contract/test_synergy_signed_optional_install.py tests/test_synergy_optional_scope.py
    tests/test_synergy_rules.py tests/test_synergy_discovery.py tests/test_synergy_insights.py tests/test_synergy_vocabulary.py
    tests/test_workspace_feature.py tests/test_native_notice.py tests/test_synergy_assessment.py
    tests/test_chat_committed_delivery.py tests/test_synergy_browser.py)
fi
env -i SYNERGY_LIVE_SYNTHETIC="$live" PATH="$PATH" HOME="$HOME" PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  OPTIONAL_SYNERGY_CHROMIUM="$CHROMIUM_BIN" OPTIONAL_SYNERGY_CAPTURES="$RUN" INTEGRAL_ENV_FILE=/dev/null TESTING=1 TEST_LOCAL_ONLY=1 INTEGRAL_TEST_DB=postgres \
  SYNERGY_PROOF_CHAT="${SYNERGY_PROOF_CHAT:-0}" SYNERGY_PROOF_UNITS="$units" RUN="$RUN" CHROMIUM_BIN="${CHROMIUM_BIN:-}" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 EMBEDDING_STORE_DRIVER=null \
  JVSPATIAL_AUTO_CREATE_INDEXES=false \
  INTEGRAL_TEST_POSTGRES_DSN="postgresql://$PGUSER:$PGPASSWORD@$PGHOST:$PGPORT/postgres" \
  .venv/bin/python -m pytest -o addopts= -q -p no:cacheprovider --tb=short -rs -s \
  "${cases[@]}"
if [[ -n "$live" || -n "$watch" ]]; then exit 0; fi
test -s "$RUN/restricted.png"
if [ "${SYNERGY_PROOF_CHAT:-0}" = 1 ]; then
  for file in chat chat-link denied withdrawn; do test -s "$RUN/$file.png"; done
else
  test -s "$RUN/corrected.png"
fi
echo "Inspect $RUN/discovery.png and $RUN/reader.png for $units available."
