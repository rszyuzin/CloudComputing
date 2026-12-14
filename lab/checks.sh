#!/usr/bin/env bash
# Runs the three required checks against the containerised service.
# Requires a fresh database (docker compose down -v && docker compose up -d)
# and: curl, jq. Set BASE to override http://localhost:8000.

set -euo pipefail

BASE="${BASE:-http://localhost:8000}"
A="Authorization: Bearer token-tenant-a"
B="Authorization: Bearer token-tenant-b"
CT="Content-Type: application/json"

HTTP_CODE=""
BODY=""

step() { printf '\n>>> %s\n' "$*"; }
ok()   { printf '[OK] %s\n' "$*"; }
fail() { printf '[FAIL] %s\n' "$*"; exit 1; }

api() {
  # api METHOD PATH AUTH [JSON_BODY]  -> sets HTTP_CODE, BODY
  local method="$1" path="$2" auth="$3" body="${4:-}"
  step "$method $path${body:+  body=$body}"
  local out
  if [[ -n "$body" ]]; then
    out=$(curl -sS -X "$method" "$BASE$path" -H "$auth" -H "$CT" -d "$body" -w $'\n%{http_code}')
  else
    out=$(curl -sS -X "$method" "$BASE$path" -H "$auth" -w $'\n%{http_code}')
  fi
  HTTP_CODE="${out##*$'\n'}"
  BODY="${out%$'\n'*}"
  printf 'HTTP %s\n' "$HTTP_CODE"
  printf 'body: %s\n' "$BODY"
}

# ===================== Check 1: Normal use =====================
printf '\n========== Check 1: Normal use (A and B complete the workflow) ==========\n'

printf '\n--- Tenant A ---\n'
api POST /courses "$A" '{"title":"Databases (A)","description":"A course"}'
[[ "$HTTP_CODE" == "201" ]] || fail "A course creation"
COURSE_A=$(echo "$BODY" | jq -r .id)

api POST /students "$A" '{"name":"Alice","email":"alice@a.example"}'
[[ "$HTTP_CODE" == "201" ]] || fail "A student creation"
STUDENT_A=$(echo "$BODY" | jq -r .id)

api POST /enrollments "$A" "{\"course_id\":$COURSE_A,\"student_id\":$STUDENT_A}"
[[ "$HTTP_CODE" == "201" ]] || fail "A enrollment"
ENR_A=$(echo "$BODY" | jq -r .id)

api PATCH "/enrollments/$ENR_A/grade" "$A" '{"grade":"5"}'
[[ "$HTTP_CODE" == "200" ]] || fail "A grade"

api GET "/courses/$COURSE_A/roster" "$A"
echo "$BODY" | jq -e '.[0].grade == "5" and .[0].name == "Alice"' >/dev/null \
  || fail "A roster should show Alice with grade 5"
ok "Tenant A completed course -> student -> enrollment -> grade -> roster."

printf '\n--- Tenant B ---\n'
api POST /courses "$B" '{"title":"Networks (B)","description":"B course"}'
[[ "$HTTP_CODE" == "201" ]] || fail "B course creation"
COURSE_B=$(echo "$BODY" | jq -r .id)

api POST /students "$B" '{"name":"Bob","email":"bob@b.example"}'
[[ "$HTTP_CODE" == "201" ]] || fail "B student creation"
STUDENT_B=$(echo "$BODY" | jq -r .id)

api POST /enrollments "$B" "{\"course_id\":$COURSE_B,\"student_id\":$STUDENT_B}"
[[ "$HTTP_CODE" == "201" ]] || fail "B enrollment"
ENR_B=$(echo "$BODY" | jq -r .id)

api PATCH "/enrollments/$ENR_B/grade" "$B" '{"grade":"4"}'
[[ "$HTTP_CODE" == "200" ]] || fail "B grade"

api GET "/courses/$COURSE_B/roster" "$B"
echo "$BODY" | jq -e '.[0].grade == "4" and .[0].name == "Bob"' >/dev/null \
  || fail "B roster should show Bob with grade 4"
ok "Tenant B completed course -> student -> enrollment -> grade -> roster."

# ===================== Check 2: Tenant isolation =====================
printf '\n========== Check 2: Tenant isolation ==========\n'

api POST /courses "$B" '{"title":"B-secret-course","description":"Only B may read"}'
[[ "$HTTP_CODE" == "201" ]] || fail "B secret course creation"
B_SECRET_ID=$(echo "$BODY" | jq -r .id)

api GET "/courses/$B_SECRET_ID" "$B"
[[ "$HTTP_CODE" == "200" ]] || fail "B should read its own course"
[[ "$(echo "$BODY" | jq -r .title)" == "B-secret-course" ]] || fail "B course title"
ok "B can access its own course (HTTP 200, title intact)."

api GET "/courses/$B_SECRET_ID" "$A"
[[ "$HTTP_CODE" == "404" ]] || fail "A must not read B's course (expected 404, got $HTTP_CODE)"
[[ "$BODY" != *"B-secret-course"* ]] || fail "A must not see B's data"
ok "A's request for B's course was rejected (HTTP 404) and did not expose B's data."

api GET "/courses/$B_SECRET_ID" "$B"
[[ "$HTTP_CODE" == "200" ]] || fail "B's course must remain readable"
[[ "$(echo "$BODY" | jq -r .title)" == "B-secret-course" ]] || fail "B course must be intact"
ok "B's record is intact and still accessible to B."

# ===================== Check 3: Plan limit =====================
printf '\n========== Check 3: Plan limit ==========\n'

# A is trial (limit 3). It has 1 course from Check 1. Fill to 3.
while true; do
  api GET /courses "$A" >/dev/null
  cur=$(echo "$BODY" | jq 'length')
  [[ "$cur" -ge 3 ]] && break
  api POST /courses "$A" "{\"title\":\"A filler $((cur+1))\"}" >/dev/null
  [[ "$HTTP_CODE" == "201" ]] || fail "A should be able to create courses up to its limit"
done

api GET /courses "$A" >/dev/null
A_COUNT_FULL=$(echo "$BODY" | jq 'length')
echo "A course count at plan limit: $A_COUNT_FULL (limit=3)"
[[ "$A_COUNT_FULL" == "3" ]] || fail "A should be at exactly 3 courses"

api POST /courses "$A" '{"title":"A over-limit"}'
[[ "$HTTP_CODE" == "402" ]] || fail "A's 4th course must be rejected with 402 (got $HTTP_CODE)"
[[ "$BODY" == *"PLAN_LIMIT_REACHED"* ]] || fail "Response should mention PLAN_LIMIT_REACHED"

api GET /courses "$A" >/dev/null
A_COUNT_AFTER=$(echo "$BODY" | jq 'length')
[[ "$A_COUNT_AFTER" == "$A_COUNT_FULL" ]] \
  || fail "A's count must not change after rejected attempt (was $A_COUNT_FULL, now $A_COUNT_AFTER)"
ok "A hit its plan limit: 4th attempt rejected (HTTP 402), count stayed at $A_COUNT_AFTER."

# B is University (limit 10). It has 2 courses. Bring to 4 — the count where A was rejected.
while true; do
  api GET /courses "$B" >/dev/null
  cur=$(echo "$BODY" | jq 'length')
  [[ "$cur" -ge 4 ]] && break
  api POST /courses "$B" "{\"title\":\"B filler $((cur+1))\"}" >/dev/null
  [[ "$HTTP_CODE" == "201" ]] || fail "B should be able to create courses up to its limit"
done

api GET /courses "$B" >/dev/null
B_COUNT=$(echo "$BODY" | jq 'length')
echo "B course count: $B_COUNT (University limit=10)"
[[ "$B_COUNT" -ge 4 ]] || fail "B should be at >= 4 courses"
ok "B (University) succeeded at the count (4) where A (trial) was rejected."

printf '\n========== ALL CHECKS PASSED ==========\n'