#!/usr/bin/env bash
#
# deploy_check.sh — telepítés-ellenőrzés (1.10).
#
# Tiszta, üres adatbázisról indítja a teljes Compose-stacket, és ellenőrzi,
# hogy a rendszer feláll, valamint hogy a kölcsönzési (és a többi) teszt zöld:
#
#   1. a Compose-image-ek build-je;
#   2. kulcsfolyamatok automata tesztje az API image-ben (a kölcsönzési teszt
#      is itt fut — DB nélkül, FakePool-lal);
#   3. tiszta indulás: a DB-kötet eldobása után friss `compose up`;
#   4. /health zöld, /health/db `seeded_roles == 3` (a seed lefutott).
#
# A stack a sikeres ellenőrzés után fut marad; leállítás: `docker compose down`.
# A `--down` kapcsolóval a szkript a végén maga állítja le (és dobja a kötetet).
#
# Használat:  scripts/deploy_check.sh [--down]
set -euo pipefail

cd "$(dirname "$0")/.."

API_URL="${API_URL:-http://localhost:8000}"
EXPECTED_ROLES="${EXPECTED_ROLES:-3}"
TEARDOWN=0
[[ "${1:-}" == "--down" ]] && TEARDOWN=1

step() { printf '\n\033[1;34m==> %s\033[0m\n' "$1"; }
ok()   { printf '\033[1;32m    ✓ %s\033[0m\n' "$1"; }
fail() { printf '\033[1;31m    ✗ %s\033[0m\n' "$1" >&2; exit 1; }

if [[ ! -f .env ]]; then
  printf '\033[1;33m    ! Nincs .env — a Compose alapértékeivel folytatom.\033[0m\n'
fi

step "1/4 — Compose-image-ek build-je"
docker compose build
ok "image-ek elkészültek"

step "2/4 — Automata tesztek (kulcsfolyamatok, köztük a kölcsönzés)"
docker compose run --rm --no-deps api python -m pytest -q
ok "tesztcsomag zöld"

step "3/4 — Tiszta indulás üres adatbázisról"
docker compose down -v --remove-orphans >/dev/null 2>&1 || true
docker compose up -d
ok "stack elindítva (friss DB-kötet)"

step "4/4 — Életjel és seed ellenőrzése"
# Várakozás az API életjelére (max ~60 mp).
for _ in $(seq 1 60); do
  if curl -fsS "${API_URL}/health" >/dev/null 2>&1; then break; fi
  sleep 1
done
curl -fsS "${API_URL}/health" >/dev/null 2>&1 || fail "/health nem válaszol"
ok "/health zöld"

DB_JSON="$(curl -fsS "${API_URL}/health/db")" || fail "/health/db nem válaszol"
ROLES="$(printf '%s' "$DB_JSON" | grep -o '"seeded_roles":[[:space:]]*[0-9]*' | grep -o '[0-9]*$')"
[[ "$ROLES" == "$EXPECTED_ROLES" ]] \
  || fail "/health/db seeded_roles=$ROLES (várt: $EXPECTED_ROLES) — $DB_JSON"
ok "/health/db zöld, seeded_roles=$ROLES"

if [[ "$TEARDOWN" == "1" ]]; then
  step "Takarítás (--down)"
  docker compose down -v --remove-orphans
  ok "stack leállítva, kötet eldobva"
else
  printf '\n\033[1;32mTelepítés-ellenőrzés sikeres.\033[0m\n'
  printf '  Web:      http://localhost:8080\n'
  printf '  API docs: %s/docs\n' "$API_URL"
  printf '  Leállítás: docker compose down\n'
fi
