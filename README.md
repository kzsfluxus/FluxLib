# FluxLib — Könyvtári Rendszer

> Egyszerű, karbantartható integrált könyvtári rendszer (ILS).
> Egy nyelv (Python/FastAPI), egy adatbázis (PostgreSQL + pgvector), egy webes
> frontend (Vue 3); a fejlesztés AI-fázisokra bontva, egymásra épülő lépésekben halad.

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20+%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Vue](https://img.shields.io/badge/Vue-3%20+%20Vite-4FC08D?logo=vuedotjs&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Status](https://img.shields.io/badge/fázis-2.3%20kész%20(embedding--pipeline)-brightgreen)

---

## Tartalom

- [Áttekintés](#áttekintés)
- [Miben tér el a megszokott könyvtári rendszerektől](#miben-tér-el-a-megszokott-könyvtári-rendszerektől)
- [Architektúra](#architektúra)
- [Könyvtárszerkezet](#könyvtárszerkezet)
- [Indítás](#indítás)
- [Konfiguráció](#konfiguráció)
- [Funkciók](#funkciók)
  - [Hitelesítés és jogosultság (1.3)](#hitelesítés-és-jogosultság-13)
  - [Olvasó-, katalógus- és kölcsönzéskezelés (1.4–1.6)](#olvasó-katalógus--és-kölcsönzéskezelés-1416)
  - [Késedelmi díj (1.7)](#késedelmi-díj-17)
  - [MARC21 import (1.8)](#marc21-import-18)
  - [Webes frontend (1.9)](#webes-frontend-19)
  - [Audit-napló + telepítés-ellenőrzés (1.10)](#audit-napló--telepítés-ellenőrzés-110)
- [Tesztek](#tesztek)
- [Jelenlegi állapot](#jelenlegi-állapot)
- [A fejlesztés következő lépései](#a-fejlesztés-következő-lépései)

---

## Áttekintés

A **FluxLib**  egy integrált könyvtári rendszer (ILS — Integrated Library System), amely a hagyományos könyvtári alapfolyamatokat (olvasónyilvántartás, katalogizálás, kölcsönzés, késedelmi díj, MARC21 import) egyetlen, modern és tesztelhető kódbázisban valósítja meg, majd erre építve fokozatosan kiterjeszti a keresést és az AI-alapú szolgáltatásokat.

A rendszer szándékosan **egy egységes technológiai vonalra** épül: a teljes
backend Python/FastAPI, az adattárolás kizárólag PostgreSQL (a vektoros keresést
is a `pgvector` kiterjesztés adja, nincs külön keresőmotor vagy dokumentum-adatbázis), a frontend pedig egyetlen Vue 3 SPA. A cél egy olyan kódbázis, amely **kicsiben is teljes és karbantartható**, mégis valódi könyvtári üzemre méretezhető.

A felület **többnyelvű** (alapnyelv angol, mellette magyar, francia és német),
és a fordítások következetesen a **könyvtártudományi szakterminológiát** követik,
nem szó szerinti, hétköznapi fordítást.

## Miben tér el a megszokott könyvtári rendszerektől

A klasszikus ILS-ek (pl. Koha, Evergreen, illetve a kereskedelmi rendszerek)
általában relációs alapokon, kulcsszavas kereséssel és nagy, többrétegű
kódbázissal dolgoznak. A FluxLib ehhez képest néhány tudatos döntésben tér el:

- **Egyetlen adatbázis mindenre, vektoros keresést is beleértve.**
  Nincs külön Elasticsearch/Solr a teljes szöveges kereséshez és nincs külön
  vektoros adatbázis a szemantikus kereséshez: mindkettő a PostgreSQL-ben él
  (FTS + `unaccent`, illetve `pgvector` embeddingek). Kevesebb mozgó alkatrész,
  egyszerűbb üzemeltetés.

- **Szemantikus és hibrid keresésre tervezve az alapoktól.**
  A séma már a kezdetektől tartalmazza a vektoros keresés helyét; a roadmap a
  kulcsszavas (FTS) és a jelentés szerinti (embedding-alapú) találatok
  **hibrid rangsorolását** célozza — nem utólag ráaggatott funkcióként, hanem
  beépített képességként.

- **Helyi, adatvédelem-barát AI.**
  Az ajánló- és chatbot-szolgáltatások **helyi LLM-re** (Ollama) és helyben
  számolt embeddingekre épülnek, így az olvasói előzmények és a tudásbázis nem
  hagyják el a rendszert. A RAG-chatbot kifejezetten **forrásmegjelöléssel**
  válaszol, és a kontextuson kívüli kérdést elhárítja.

- **Üzleti logika az alkalmazásrétegben, tesztelhetően.**
  A kulcsszabályok (kiskorú/kezes ellenőrzés, késedelmi díj számítása maximált
  összeggel) az alkalmazásrétegben, automata tesztekkel lefedve élnek — nem
  tárolt eljárásokban elrejtve. A tesztek **élő adatbázis nélkül** futnak.

- **Életkor mint számított, nem tárolt érték.**
  Nincs `is_minor` oszlop: a kiskorúság a `birth_date`-ből kölcsönzéskor
  számítódik, mert időfüggő — így mindig pontos, nem évül el egy mentett flag.

- **MARC21 a könyvtári valóság szerint, modern tárolással.**
  Az import megőrzi az eredeti MARC rekordot (`marc_source`), és emellett
  előállít belőle géppel kereshető **Dublin Core** metaadatot (`JSONB`).
  Az import rekordonként atomi, és egy hibás rekord nem állítja meg a folyamatot.

- **Többnyelvűség szakterminológiai igényességgel.**
  A felület négy nyelven (en/hu/fr/de) érhető el, beégetett szöveg nélkül, és a
  fordítások az adott nyelv katalogizálási/könyvtári terminológiáját követik.

## Architektúra

### Technológiai vonal

- **Backend:** FastAPI, `asyncpg` connection pool (a `lifespan` hozza létre, az
  `app.state.pool` tárolja). Jelszó-hash: argon2. Hitelesítés: JWT.
- **Adatbázis:** PostgreSQL 16, kiterjesztésekkel:
  - `pgcrypto` — UUID-k,
  - `vector` (pgvector) — embeddingek a 2. fázistól,
  - `unaccent` — ékezet-toleráns teljes szöveges keresés a 2. fázistól.
- **Frontend:** Vue 3 + Vite + TypeScript + Tailwind CSS SPA, `vue-i18n`,
  `pinia` (auth állapot), `vue-router` (auth guard).
- **Futtatás:** Docker Compose — `db`, `api` és `web` szolgáltatás.

### Adatbázis-séma — kulcsdöntések

- **`readers` vs. `users`:** az olvasók a könyvtár tagjai (fizikai személyek);
  a `users` a belépési fiókok (személyzet + opcionálisan önkiszolgáló olvasók).
  Egy `user` opcionálisan kapcsolódhat egy `reader`-höz a `reader_id`-n keresztül.
- **Kiskorúság számítva, nem tárolva:** a `readers.birth_date`: nincs `is_minor` oszlop, az életkor és a kiskorú-státusz az alkalmazásrétegben, kölcsönzéskor dől el.
- **`bibliographic_records` vs. `book_instances`:** a cím szintű metaadat a
  bibliográfiai rekordban él (`dublin_core JSONB` + `marc_source TEXT`), a fizikai
  példányok pedig külön sorok, önálló `status`-szal és `barcode`-dal.
- **Előjegyzés cím szinten:** a sorban állás a `bibliographic_record_id` ellen
  történik, nem egy konkrét példányra.
- **RBAC:** `roles` → `role_permissions` → `permissions`. A jogosultságok
  szöveges kódok: `CATALOG_READ`, `CATALOG_WRITE`, `READER_READ`, `READER_WRITE`,
  `LOAN_MANAGE`, `USER_MANAGE`. Három seedelt szerepkör: `admin` (mind),
  `librarian` (katalógus + olvasók + kölcsönzés), `reader` (csak olvasói önkiszolgálás).
- **`audit_log`:** `BIGINT GENERATED ALWAYS AS IDENTITY` kulccsal (nem UUID),
  append-only, nagy mennyiségű naplózáshoz. A naplóírás *best-effort* (a hibája
  nem buktatja a fő műveletet); a lekérdezés `USER_MANAGE`-hez kötött (1.10).

## Könyvtárszerkezet

```
api/                       # FastAPI alkalmazás
  main.py                  # app, lifespan (pool + admin bootstrap + éjszakai díj-ütemező), health
  db.py                    # asyncpg pool: create_pool() + get_pool() függőség
  security.py              # argon2 hash + JWT kódolás/dekódolás (FastAPI/DB nélkül)
  deps.py                  # get_current_user (401) + require_permission(code) (403)
  fees.py                  # késedelmi díj: compute_overdue_fee + apply_overdue_fees (1.7)
  marc.py                  # MARC21 → bib/példányok leképezés + Dublin Core (pymarc, 1.8)
  audit.py                 # audit-napló: record_audit (best-effort) + művelet-kódok (1.10)
  routers/auth.py          # POST /auth/login, GET /auth/me, GET /auth/protected (demó)
  routers/readers.py       # olvasó CRUD + kiskorú/kezes validáció (1.4)
  routers/catalog.py       # bibliográfiai rekord + példányok CRUD (1.5)
  routers/marc_import.py   # POST /catalog/import/marc — .mrc feltöltés → katalógus (1.8)
  routers/loans.py         # kölcsönzés / visszavétel / hosszabbítás (1.6) + POST /overdue/run (1.7)
  routers/reservations.py  # cím szintű előjegyzési sor (1.6)
  routers/audit.py         # GET /audit — audit-napló lekérdezése (USER_MANAGE, 1.10)
  conftest.py              # FakePool + dependency-override fixture-ök (teszt DB nélkül)
  tests/                   # pytest: security, login/RBAC, readers, catalog, loans, reservations, fees, marc, audit
  Dockerfile, requirements.txt
db/
  schema.sql               # PostgreSQL séma + seed (első DB-indításkor automatikusan betöltődik)
  sample/sample.mrc        # minta MARC21 állomány az import teszteléséhez (1.8)
scripts/
  deploy_check.sh          # telepítés-ellenőrzés: tiszta Compose-indulás + tesztek (1.10)
frontend/                  # Vue 3 + Vite + TypeScript + Tailwind SPA (1.9)
  i18n/locales/            # en/hu/fr/de fordítások (igazságforrás; check_keys.py ellenőrzi a paritást)
  src/
    api/                   # fetch kliens (/api prefix + JWT) + típusok + kölcsönzési segédfüggvények
    stores/auth.ts         # pinia: token + aktuális felhasználó
    i18n.ts                # vue-i18n beállítás (../i18n/locales/*, en fallback, localStorage)
    router.ts              # vue-router + auth guard
    views/                 # Login, Catalog(+record), Patrons(+detail), Circulation
    components/            # AppHeader, LanguageSwitcher, StatusBadge, ActiveLoansTable
  Dockerfile, nginx.conf   # build → nginx szolgálja a dist-et, /api → api:8000 proxy
docker-compose.yml         # db + api + web (frontend a :8080-on)
.env.example               # DB_PASSWORD, JWT_SECRET, BOOTSTRAP_ADMIN_*, OVERDUE_FEE_*
```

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

Frontend fejlesztői mód (Docker nélkül):

```bash
cd frontend && npm install && npm run dev   # a Vite a /api-t a localhost:8000-ra proxyzza
```

## Konfiguráció

A beállítások a `.env` fájlból jönnek (sablon: `.env.example`).

| Változó                                             | Szerep                                                                                        |
| --------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `DB_PASSWORD`                                       | A PostgreSQL jelszava.                                                                        |
| `JWT_SECRET`                                        | A JWT aláírókulcs. Éles környezetben cseréld hosszú, véletlen titokra.                        |
| `JWT_EXPIRE_MINUTES`                                | A token élettartama percben.                                                                  |
| `BOOTSTRAP_ADMIN_USER` / `BOOTSTRAP_ADMIN_PASSWORD` | Üres adatbázis esetén induláskor létrejön egy admin fiók. Üres jelszónál a bootstrap kimarad. |
| `OVERDUE_FEE_HOUR`                                  | Az éjszakai díjszámító feladat futási órája (helyi idő).                                      |
| `OVERDUE_FEE_PER_DAY`                               | Napi díjtétel.                                                                                |
| `OVERDUE_FEE_MAX`                                   | Kölcsönzésenkénti maximált díj.                                                               |
| `OVERDUE_FEE_GRACE_DAYS`                            | Türelmi napok száma.                                                                          |

## Funkciók

### Hitelesítés és jogosultság (1.3)

JWT-alapú bejelentkezés, argon2 jelszó-hash, szerepkör-alapú jogosultság (RBAC).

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

### Olvasó-, katalógus- és kölcsönzéskezelés (1.4–1.6)

- **Olvasókezelés (1.4):** olvasó CRUD, az életkor a `birth_date`-ből származik;
  kiskorú olvasó kezes (`guardian_id`) nélkül nem rögzíthető teljes jogúként.
- **Katalógus (1.5):** bibliográfiai rekordok és könyvpéldányok CRUD-ja; egy
  címhez több példány vehető fel, mindegyik önálló állapottal
  (`available` / `on_loan` / `reserved` / `withdrawn` / `lost`), vonalkóddal és
  telephellyel.
- **Kölcsönzés (1.6):** kölcsönzés / visszavétel / hosszabbítás, valamint cím
  szintű előjegyzés. Kölcsönzéskor a példány `on_loan`, visszavételkor `available`
  lesz, a határidő számítódik, és a kiskorú-szabály érvényesül.

### Késedelmi díj (1.7)

Éjszakai háttérfeladat (APScheduler), amely a lejárt, vissza nem hozott
kölcsönzésekre kiszámítja és frissíti a díjat (napi tétel × késedelmi napok,
türelmi idővel, kölcsönzésenként maximálva). A logika az alkalmazásrétegben él,
tesztelhetően, és kézzel is futtatható:

```bash
curl -s -X POST localhost:8000/loans/overdue/run \
  -H "Authorization: Bearer $TOKEN"
```

### MARC21 import (1.8)

`.mrc` állomány feltöltése a katalógusba (`pymarc`): cím szintű rekord +
példányok, Dublin Core előállítással, az eredeti MARC megőrzésével
(`marc_source`). A példányok a **949** tételmezőből jönnek (vonalkód: `$i`,
telephely-kód: `$b`). Az import rekordonként atomi; a hibás rekord (hiányzó cím,
duplikált vonalkód) kimarad, és a válasz hibalistájába kerül — az import nem áll meg.

```bash
# minta állomány: db/sample/sample.mrc (3 cím, 6 példány)
curl -s -X POST localhost:8000/catalog/import/marc \
  -H "Authorization: Bearer $TOKEN" \
  -F 'file=@db/sample/sample.mrc'
# → {"records_imported":3,"instances_imported":6,"skipped":0,"errors":[]}
```

### Webes frontend (1.9)

Vue 3 + Vite + TypeScript + Tailwind CSS SPA: katalógus (lista + keresés),
olvasói profil, kölcsönzési felület (kölcsönzés/visszavétel/hosszabbítás).
Reszponzív, mobilt is lefedi. A `docker compose` a `web` konténerben buildeli,
és nginx szolgálja ki (`/api` a backendhez proxyzva).

Többnyelvű (`vue-i18n`): alapnyelv **angol** (`en`), továbbá `hu`/`fr`/`de`;
a szövegek a `frontend/i18n/locales/*.json`-ból jönnek (beégetett szöveg nincs),
a nyelvváltó választása `localStorage`-ban marad meg. A négy nyelv kulcs-paritását
a `python3 frontend/i18n/check_keys.py` ellenőrzi.

### Audit-napló + telepítés-ellenőrzés (1.10)

A lényeges műveletek (bejelentkezés, olvasó-/katalógus-/példány-CRUD, kölcsönzés,
visszavétel, hosszabbítás, késedelmi-díj futtatás, előjegyzés, MARC import) az
`audit_log`-ba kerülnek a végrehajtó felhasználóval, művelet-kóddal és érintett
entitással együtt. A naplóírás **best-effort**: ha a bejegyzés beszúrása elszáll,
a fő művelet attól még sikeres marad (a hibát logoljuk). A napló lekérdezése
rendszer-adminisztrátori jog (`USER_MANAGE`) mellett, szűrhetően:

```bash
curl -s "localhost:8000/audit?action=LOAN_CREATE" \
  -H "Authorization: Bearer $TOKEN"
```

A **telepítés-ellenőrzés** üres adatbázisról indítja a teljes stacket, és
ellenőrzi a tiszta felállást (build → tesztek → friss `compose up` → `/health`
és `/health/db` `seeded_roles: 3`):

```bash
scripts/deploy_check.sh          # a stack fut marad
scripts/deploy_check.sh --down   # a végén leállítja és eldobja a kötetet
```

## Tesztek

```bash
cd api && pip install -r requirements.txt && pytest
```

A tesztek élő adatbázis nélkül futnak (a poolt `FakePool`, a hitelesítést
`dependency_overrides` helyettesíti). Lefedettség: security, login/RBAC, olvasók,
katalógus, kölcsönzés, előjegyzés, késedelmi díj, MARC import, audit-napló.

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
- [x] 1.10 Audit-napló + alap tesztek + telepítés-ellenőrzés (1. fázis lezárva)
- [x] 2.1 Teljes szöveges keresés (FTS: `hungarian_unaccent` config, súlyozott `tsvector` + GIN, `GET /catalog/search`)
- [x] 2.2 Fazettás böngészés (`GET /catalog/browse`: szerző / év / nyelv / elérhetőség szűrők + fazetta-darabszámok)
- [x] 2.3 Embedding-pipeline (`embedding vector(384)`, `sentence-transformers`; generálás gyarapításkor + `POST /catalog/embeddings/backfill`)

A teljes részfeladat-lista: `Konyvtari_rendszer_feladatlista.md`.

## A fejlesztés következő lépései

A fejlesztés egymásra épülő fázisokban halad. Az **1. fázis lezárult** (mag,
működő ILS); a **2. fázis (keresés)** folyamatban van (teljes szöveges keresés,
fazettás böngészés és embedding-pipeline kész), majd az AI-szolgáltatások
következnek.

**Soron következő — 2.4: Szemantikus keresés** (lekérdezés-embedding → pgvector
hasonlósági keresés koszinusz/L2 szerint, vektor-index).

**2. fázis — Keresés.**
A teljes szöveges keresés (`tsvector` + GIN, `hungarian_unaccent`) **— kész
(2.1)**, a fazettás böngészés **— kész (2.2)** és az embedding-pipeline
(`sentence-transformers`, `pgvector`) **— kész (2.3)**; ezt követi a szemantikus
keresés és végül a kulcsszavas + szemantikus találatok **hibrid rangsorolása**.

**3. fázis — AI-szolgáltatások.**
Olvasói preferencia-embedding az előzményekből, tartalom-alapú ajánló, helyi LLM
integráció (Ollama), RAG tudásbázis és forrásmegjelöléssel válaszoló RAG-chatbot,
majd mindezek megjelenítése a frontenden.

**4. fázis — Digitális / webarchívum (csak valós igény esetén).**
Webcrawl + WARC archiválás, tartalomkinyerés, OCR, NLP-feldolgozás (kulcsszó,
entitás, téma), metaadat-indexelés és természetes nyelvű különgyűjteményi
keresőfelület.

A részletes, függőség-rendezett feladatlista — minden lépésnél a `függ:` és a
`kész, ha:` feltétellel — a `Konyvtari_rendszer_feladatlista.md` fájlban található.
</content>
</invoke>
