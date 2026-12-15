#!/usr/bin/env bash
# Smoke test of the running compose stack: health, docs, and the A -> B integration endpoint.
set -euo pipefail
A=${A_URL:-http://localhost:8000}
B=${B_URL:-http://localhost:8001}

check() { # name url expected_status
    code=$(curl -s -o /dev/null -w '%{http_code}' "$2")
    [ "$code" = "$3" ] && echo "ok   $1 ($code)" || { echo "FAIL $1: got $code, expected $3"; exit 1; }
}

check "A health"         "$A/health/"        200
check "B health"         "$B/health/"        200
check "A swagger"        "$A/api/docs/"      200
check "B swagger"        "$B/api/docs/"      200
check "A catalog"        "$A/api/v1/books/"  200
check "B requires JWT"   "$B/api/v1/stock/"  401

# A asks B for stock of a book. The catalog is empty on a fresh stack, so expect 404 from A itself
# (not 5xx): proves A is up and routing works; the full flow is covered by the test-suites.
check "A availability route" "$A/api/v1/books/999999/availability/" 404
echo "smoke test passed"
