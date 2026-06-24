# FluxLib  Könyvtári Rendszer

Reális, karbantartható ILS. Egy nyelv (Python/FastAPI), egy adatbázis
(PostgreSQL + pgvector), egy webes frontend; az AI fázisokra bontva ráépül.

## Indítás

```bash
cp .env.example .env      # állítsd be a jelszót
docker compose up --build
```

- Webes felület: http://localhost:8080
- API: http://localhost:8000  (dokumentáció: /docs)
- Életjel: http://localhost:8000/health
- DB-ellenőrzés: http://localhost:8000/health/db  → `seeded_roles: 3` ha minden rendben

A `db/schema.sql` az adatbázis első indulásakor automatikusan lefut
(táblák + szerepkör/jogosultság seed).

## Hitelesítés (1.3)

JWT-alapú bejelentkezés, argon2 jelszó-hash, szerepkör-alapú jogosultság.

- Első indításkor a `.env` `BOOTSTRAP_ADMIN_PASSWORD` mezőjéből létrejön egy
  admin fiók (csak ha még nincs egyetlen felhasználó sem).
- Bejelentkezés: `POST /auth/login` (`username` + `password` űrlap) → JWT.
  A `/docs` "Authorize" gombja közvetlenül használja.
- Saját adat: `GET /auth/me`. Jog-ellenőrzött demó: `GET /auth/protected`
  (csak `USER_MANAGE` joggal; egyébként 403, token nélkül 401).

```bash
# token kérése
curl -s -X POST localhost:8000/auth/login \
  -d 'username=admin&password=...' | jq -r .access_token
```

### Tesztek

```bash
cd api && pip install -r requirements.txt && pytest
```

A tesztek élő adatbázis nélkül futnak (a poolt FakePool, a hitelesítést
`dependency_overrides` helyettesíti).

## MARC21 import (1.8)

`.mrc` állomány feltöltése a katalógusba (`pymarc`): cím szintű rekord +
példányok, Dublin Core előállítással, az eredeti MARC megőrzésével
(`marc_source`). A példányok a **949** tételmezőből jönnek (vonalkód: `$i`,
telephely-kód: `$b`). Hibás rekord (hiányzó cím, duplikált vonalkód) kimarad,
és a válasz hibalistájába kerül — az import nem áll meg.

```bash
# minta állomány: db/sample/sample.mrc (3 cím, 6 példány)
curl -s -X POST localhost:8000/catalog/import/marc \
  -H "Authorization: Bearer $TOKEN" \
  -F 'file=@db/sample/sample.mrc'
# → {"records_imported":3,"instances_imported":6,"skipped":0,"errors":[]}
```

## Webes frontend (1.9)

Vue 3 + Vite + TypeScript + Tailwind CSS SPA: katalógus (lista + keresés),
olvasói profil, kölcsönzési felület (kölcsönzés/visszavétel/hosszabbítás).
Reszponzív, mobilt is lefedi. A `docker compose` a `web` konténerben buildeli,
és nginx szolgálja ki (`/api` a backendhez proxyzva).

Többnyelvű (`vue-i18n`): alapnyelv **angol** (`en`), továbbá `hu`/`fr`/`de`;
a szövegek a `frontend/i18n/locales/*.json`-ból jönnek (beégetett szöveg nincs),
a nyelvváltó választása `localStorage`-ban marad meg. A négy nyelv kulcs-paritását
a `python3 frontend/i18n/check_keys.py` ellenőrzi.

```bash
# fejlesztői mód (Docker nélkül), a Vite a /api-t a localhost:8000-ra proxyzza
cd frontend && npm install && npm run dev
```

## Jelenlegi állapot

- [x] 1.1 Projekt-alap (Compose, FastAPI, health végpontok)
- [x] 1.2 Adatbázis-séma (ILS alaptáblák, indexek, RBAC seed)
- [x] 1.3 Hitelesítés + RBAC (JWT, argon2, `require_permission`)
- [x] 1.4 Olvasókezelés (CRUD, kiskorú/kezes logika)
- [x] 1.5 Katalógus (bibliográfiai rekord + példányok CRUD)
- [x] 1.6 Kölcsönzés (kölcsönzés/visszavétel/hosszabbítás + előjegyzés)
- [x] 1.7 Késedelmi díj (éjszakai háttérfeladat + `POST /loans/overdue/run`)
- [x] 1.8 MARC21 import (pymarc, Dublin Core, `POST /catalog/import/marc`)
- [x] 1.9 Webes frontend (Vue 3 + Vite + Tailwind + vue-i18n, en/hu/fr/de)
- [ ] 1.10 Audit + tesztek  ← következő

A teljes részfeladat-lista: `Konyvtari_rendszer_feladatlista.md`.
