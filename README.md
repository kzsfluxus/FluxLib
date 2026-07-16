# FluxLib — Könyvtári Rendszer

> Egyszerű, karbantartható integrált könyvtári rendszer (ILS).
> Egy nyelv (Python/FastAPI), egy adatbázis (PostgreSQL + pgvector), egy webes
> frontend (Vue 3); a fejlesztés AI-fázisokra bontva, egymásra épülő lépésekben halad.

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20+%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Vue](https://img.shields.io/badge/Vue-3%20+%20Vite-4FC08D?logo=vuedotjs&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Status](https://img.shields.io/badge/fázis-4.6%20kész%20(teljes%20roadmap%20lezárva)-brightgreen)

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
  - [Keresés (2.1–2.5)](#keresés-2125)
  - [AI-szolgáltatások (3.1–3.6)](#ai-szolgáltatások-3136)
  - [Webarchívum (4.1–4.6)](#webarchívum-4146)
- [Tesztek](#tesztek)
- [Jelenlegi állapot](#jelenlegi-állapot)
- [A fejlesztés következő lépései](#a-fejlesztés-következő-lépései)

---

## Áttekintés

A **FluxLib** egy integrált könyvtári rendszer (ILS — *Integrated Library
System*), amely a könyvtári működés teljes alapfolyamatát — olvasónyilvántartás,
katalogizálás, kölcsönzés és előjegyzés, késedelmidíj-kezelés, valamint
MARC21-alapú állománygyarapítás — egyetlen, koherens és végponttól végpontig
tesztelt kódbázisban egyesíti. A klasszikus ILS-funkcionalitásra a rendszer
korszerű kereső- és AI-réteget épít: ékezet-toleráns teljes szöveges keresést,
fazettás böngészést, valamint vektoralapú szemantikus és hibrid találati
rangsorolást. A cél egy **kicsiben is teljes, hosszú távon karbantartható**
architektúra, amely valódi könyvtári üzemre is méretezhető.

> **English.** **FluxLib** is an integrated library system (ILS) that unifies
> the full core of library operations — patron management, cataloguing,
> circulation and holds, overdue-fine handling, and MARC21-based acquisitions —
> in a single, coherent, end-to-end tested codebase. On top of classic ILS
> functionality it adds a modern search and AI layer: accent-tolerant full-text
> search, faceted browsing, and vector-based semantic and hybrid ranking. The
> goal is an architecture that is **complete even at small scale and maintainable
> for the long term**, yet scalable to real library operations.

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
- **Futtatás:** Docker Compose — `db`, `api`, `web` és `ollama` szolgáltatás
  (az API az Ollama nélkül is működik, az AI-végpontok ilyenkor 503-at adnak).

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
  embeddings.py            # szemantikus embeddingek: sentence-transformers, lusta betöltés (2.3)
  preferences.py           # olvasói preferencia-vektor: súlyozott, lecsengő átlag (3.1)
  llm.py                   # helyi LLM: Ollama httpx-kliens, prompt-sablon, típusos hibák (3.3)
  knowledge.py             # RAG tudásbázis: darabolás + idempotens betöltés + keresés (3.4)
  rag.py                   # RAG-chatbot logika: küszöb, számozott kontextus, rendszerprompt (3.5)
  archive.py               # webarchívum: httpx letöltés + warcio WARC-írás + napló (4.1)
  extract.py               # tartalomkinyerés: trafilatura fő szöveg + metaadat a WARC-okból (4.2)
  ocr.py                   # OCR: Tesseract szöveg képekből/PDF-ekből, oldalankénti döntéssel (4.3)
  nlp.py                   # NLP: KeyBERT kulcsszavak + huspacy entitások + BERTopic témák (4.4)
  archive_index.py         # metaadat + indexelés: AI-metaadat → Dublin Core + embedding (4.5)
  routers/auth.py          # POST /auth/login, GET /auth/me, GET /auth/protected (demó)
  routers/readers.py       # olvasó CRUD + kiskorú/kezes validáció (1.4)
  routers/catalog.py       # bib CRUD (1.5) + /search FTS (2.1) + /browse (2.2) + semantic/hybrid (2.4–2.5)
  routers/marc_import.py   # POST /catalog/import/marc — .mrc feltöltés → katalógus (1.8)
  routers/loans.py         # kölcsönzés / visszavétel / hosszabbítás (1.6) + POST /overdue/run (1.7)
  routers/reservations.py  # cím szintű előjegyzési sor (1.6)
  routers/preferences.py   # GET /readers/{id}/preference + rebuild végpontok (3.1)
  routers/recommendations.py  # GET /readers/{id}/recommendations — tartalom-alapú ajánló (3.2)
  routers/ai.py            # POST /ai/generate (USER_MANAGE) + GET /ai/health (3.3)
  routers/knowledge.py     # tudásbázis: betöltés/lista/törlés + szemantikus /search (3.4)
  routers/chat.py          # POST /ai/chat — RAG-chatbot forráshivatkozással (3.5)
  routers/archive.py       # webarchívum: cél-CRUD + /run + napló (4.1) + /extract/run + dokumentumok (4.2) + /ocr/run (4.3) + /nlp/run (4.4) + /index/run + keresés (4.5)
  routers/audit.py         # GET /audit — audit-napló lekérdezése (USER_MANAGE, 1.10)
  conftest.py              # FakePool + dependency-override fixture-ök (teszt DB nélkül)
  tests/                   # pytest: security, login/RBAC, readers, catalog, loans, reservations, fees, marc, audit, embeddings, preferences, recommendations, ai, knowledge, chat, archive, extract, ocr, nlp, archive_index
  Dockerfile, requirements.txt
db/
  schema.sql               # PostgreSQL séma + seed (első DB-indításkor automatikusan betöltődik)
  migrations/              # idempotens migrációk meglévő adatbázishoz (2.1 … 4.1)
  sample/sample.mrc        # minta MARC21 állomány az import teszteléséhez (1.8)
  knowledge/               # minta RAG-források: szabályzat, GYIK, nyitvatartás (3.4)
scripts/
  deploy_check.sh          # telepítés-ellenőrzés: tiszta Compose-indulás + tesztek (1.10)
  backfill_embeddings.py   # hiányzó rekord-embeddingek visszamenőleges feltöltése (2.3)
  load_knowledge.py        # a db/knowledge/*.md betöltése a RAG tudásbázisba (3.4)
frontend/                  # Vue 3 + Vite + TypeScript + Tailwind SPA (1.9)
  i18n/locales/            # en/hu/fr/de fordítások (igazságforrás; check_keys.py ellenőrzi a paritást)
  src/
    api/                   # fetch kliens (/api prefix + JWT) + típusok + kölcsönzési + ai (3.6) + archive (4.6) segédfüggvények
    stores/auth.ts         # pinia: token + aktuális felhasználó
    i18n.ts                # vue-i18n beállítás (../i18n/locales/*, en fallback, localStorage)
    router.ts              # vue-router + auth guard
    views/                 # Login, Catalog(+record), Patrons(+detail), Circulation, Archive(+document) (4.6)
    components/            # AppHeader, LanguageSwitcher, StatusBadge, ActiveLoansTable, ChatPanel (3.6)
  Dockerfile, nginx.conf   # build → nginx szolgálja a dist-et, /api → api:8000 proxy
docker-compose.yml         # db + api + web + ollama; archive_data kötet a WARC-oknak (4.1)
.env.example               # DB_PASSWORD, JWT_SECRET, BOOTSTRAP_ADMIN_*, OVERDUE_FEE_*, EMBEDDING_MODEL, PREFERENCE_HALF_LIFE_DAYS, OLLAMA_*, KNOWLEDGE_CHUNK_CHARS, RAG_*, ARCHIVE_*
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
- AI-ellenőrzés: http://localhost:8000/ai/health  → az Ollama és a modell állapota

A `db/schema.sql` az adatbázis első indulásakor automatikusan lefut
(táblák + szerepkör/jogosultság seed).

A helyi LLM-hez (3.3+) a modell letöltése egyszeri kézi lépés (a letöltött
modell az `ollama_data` kötetben megmarad):

```bash
docker compose exec ollama ollama pull llama3.2
```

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
| `EMBEDDING_MODEL`                                   | A sentence-transformers modell a szemantikus embeddingekhez (2.3).                            |
| `PREFERENCE_HALF_LIFE_DAYS`                         | Az olvasói előzmény-események súlyának fél-élete napokban (3.1).                              |
| `OLLAMA_URL` / `OLLAMA_MODEL` / `OLLAMA_TIMEOUT_SECONDS` | A helyi LLM elérése és modellje (3.3). Az API az Ollama nélkül is működik.               |
| `KNOWLEDGE_CHUNK_CHARS`                             | Egy tudásbázis-darab célhossza karakterben (3.4).                                             |
| `RAG_MIN_SCORE` / `RAG_TOP_K`                       | A chatbot fedezeti küszöbe és a kontextusba kerülő darabszám (3.5).                           |
| `ARCHIVE_CRAWL_HOUR`                                | Az éjszakai webarchívum-futás órája (4.1).                                                    |
| `ARCHIVE_FETCH_TIMEOUT_SECONDS`                     | Egy archív letöltés időkorlátja másodpercben (4.1).                                           |
| `OCR_LANGS`                                         | A Tesseract nyelve(i) a szkennelt anyagokhoz, pl. `hun` vagy `hun+eng` (4.3).                 |
| `OCR_PDF_MAX_PAGES`                                 | Dokumentumonként legfeljebb ennyi PDF-oldal kerül feldolgozásra (4.3).                        |
| `NLP_KEYWORDS_TOP_K`                                | Dokumentumonként kinyert súlyozott kulcsszavak száma (4.4).                                   |
| `NLP_SPACY_MODEL`                                   | A huspacy magyar modell a névelem-felismeréshez (4.4).                                        |
| `NLP_TOPIC_MIN_DOCS`                                | Ennyi dokumentumtól fut a témamodellezés (alatta kimarad, 4.4).                               |
| `NLP_MAX_TEXT_CHARS`                                | A modelleknek átadott szöveg hossz-korlátja karakterben (4.4).                                |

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

### Keresés (2.1–2.5)

A FluxLib négy, egymást kiegészítő keresési módot kínál a katalógus felett,
mindet ugyanazon a PostgreSQL-adatbázison:

- **Teljes szöveges keresés (2.1).** Magyar szótövezésű, **ékezet-toleráns**
  keresés egyetlen `hungarian_unaccent` szövegkeresési konfigurációval: az
  „arvizturo” megtalálja az „árvíztűrő”-t és fordítva. A találatok súlyozottan
  rangsorolódnak (cím > szerző > leírás) egy generált `tsvector` és GIN index
  felett. Végpont: `GET /catalog/search`.
- **Fazettás böngészés (2.2).** Szűrés szerző, kiadási év, nyelv és elérhetőség
  szerint, fazetta-darabszámokkal; minden fazetta a *saját dimenziója nélkül*
  számol, így a kiválasztott érték mellett is láthatók a többi lehetőségek.
  Végpont: `GET /catalog/browse`.
- **Szemantikus keresés (2.4).** A lekérdezésből helyben számolt mondat-embedding
  (`sentence-transformers`, többnyelvű modell), majd `pgvector` koszinusz-
  hasonlóság HNSW indexszel — **jelentés szerinti**, nem csupán kulcsszavas
  találatokkal. Végpont: `GET /catalog/search/semantic`.
- **Hibrid rangsor (2.5).** A kulcsszavas (FTS) és a jelentés szerinti
  (szemantikus) rangsor egyetlen, súlyozott listába fésülése **Reciprocal Rank
  Fusion**-nel — robusztusan jobb relevancia, mint bármelyik mód önmagában.
  Végpont: `GET /catalog/search/hybrid`.

A keresési mód a webes katalógusban váltható (böngészés / szemantikus / hibrid).

**Miben más, mint a megszokott ILS-keresés.** A klasszikus könyvtári rendszerek
(pl. Koha, Evergreen) jellemzően kulcsszavas/boolean keresést kínálnak, gyakran
külön keresőmotorra (Solr, Elasticsearch) támaszkodva. A FluxLib ettől három
ponton tér el érdemben:

- **Egyetlen adatbázis, külső komponensek nélkül.** A teljes szöveges és a
  vektoros keresés is a PostgreSQL-ben él (FTS + `unaccent`, illetve `pgvector`)
  — nincs külön index-szolgáltatás vagy vektoradatbázis, amelyet szinkronban
  kellene tartani.
- **Jelentés szerinti és hibrid keresés beépítve.** A szemantikus találatok nem
  kulcsszó-egyezésre, hanem a tartalom jelentésére épülnek; a hibrid mód pedig a
  kulcsszavas és a jelentés szerinti erősségeket egyetlen rangsorban egyesíti —
  nem utólag ráaggatott bővítményként, hanem beépített képességként.
- **Helyben számolt, adatvédelem-barát embeddingek.** Az embedding-modell helyben
  fut; a lekérdezések és a katalógus tartalma nem hagyják el a rendszert, külső
  API-hívás nélkül.

> **English.**
> FluxLib offers four complementary search modes over the catalogue, all on the
> same PostgreSQL database:
>
> - **Full-text search (2.1).** Hungarian-stemmed, **accent-tolerant** search
>   through a single `hungarian_unaccent` text-search configuration: "arvizturo"
>   finds "árvíztűrő" and vice versa. Results are ranked by weight
>   (title > author > description) over a generated `tsvector` and a GIN index.
>   Endpoint: `GET /catalog/search`.
> - **Faceted browse (2.2).** Filtering by author, publication year, language and
>   availability, with facet counts; each facet is computed *excluding its own
>   dimension*, so the other options stay visible even after a value is selected.
>   Endpoint: `GET /catalog/browse`.
> - **Semantic search (2.4).** A sentence embedding computed locally from the
>   query (`sentence-transformers`, multilingual model), then `pgvector` cosine
>   similarity with an HNSW index — **meaning-based** results, not just keyword
>   matches. Endpoint: `GET /catalog/search/semantic`.
> - **Hybrid ranking (2.5).** The keyword (FTS) and meaning-based (semantic)
>   rankings are fused into a single weighted list with **Reciprocal Rank
>   Fusion** — robustly better relevance than either mode alone. Endpoint:
>   `GET /catalog/search/hybrid`.
>
> The search mode is switchable in the web catalogue (browse / semantic / hybrid).
>
> **How it differs from typical ILS search.** Classic library systems (e.g. Koha,
> Evergreen) usually offer keyword/boolean search, often backed by a separate
> search engine (Solr, Elasticsearch). FluxLib differs in three substantive ways:
>
> - **One database, no external components.** Both full-text and vector search
>   live in PostgreSQL (FTS + `unaccent`, and `pgvector`) — there is no separate
>   index service or vector database to keep in sync.
> - **Meaning-based and hybrid search built in.** Semantic results are based on
>   the meaning of the content rather than keyword matches, and the hybrid mode
>   unites keyword and semantic strengths in a single ranking — a built-in
>   capability, not a bolted-on add-on.
> - **Locally computed, privacy-friendly embeddings.** The embedding model runs
>   locally; queries and catalogue content never leave the system, with no
>   external API calls.

### AI-szolgáltatások (3.1–3.6)

A keresési rétegre épülő AI-funkciók mind **helyben futnak** (helyi
embedding-modell + helyi LLM az Ollamán keresztül), így az olvasói előzmények
és a tudásbázis tartalma nem hagyják el a rendszert.

- **Olvasói preferencia-embedding (3.1).** A rendszer minden olvasóhoz egy
  preferencia-vektort tart karban (`readers.preference_embedding`), amely az
  előzményeiből — kölcsönzött (1,0 súly) és előjegyzett (0,5 súly) címek
  rekord-embeddingjeiből — számított, **időben lecsengő súlyozott átlag**
  (fél-élet: `PREFERENCE_HALF_LIFE_DAYS`, alapból 180 nap): a friss érdeklődés
  többet nyom a latban, a régi ízlés fokozatosan halványul. A vektor
  kölcsönzéskor és előjegyzéskor *best-effort* frissül (a fő műveletet sosem
  buktatja), és kézzel is újraszámolható — olvasónként
  (`POST /readers/{id}/preference/rebuild`) vagy kötegben
  (`POST /readers/preferences/rebuild`, pl. egy embedding-backfill után).
- **Tartalom-alapú ajánló (3.2).** A `GET /readers/{id}/recommendations` a
  katalógusból a preferencia-vektorhoz **jelentésben legközelebbi** címeket
  adja vissza (pgvector koszinusz-hasonlóság, hasonlósági score-ral), kihagyva,
  amit az olvasó már ismer: a valaha kölcsönzött és az aktívan előjegyzett
  címeket. Az `available_only=true` paraméterrel csak elérhető példányú címek
  jönnek. Előzmények nélküli olvasó üres listát kap — nem hibát.
- **Helyi LLM integráció (3.3).** A Compose-stack `ollama` szolgáltatása helyi
  nagynyelvi modellt ad a rendszer alá (alapból `llama3.2`). A generálás
  **determinisztikus** (0 hőmérséklet + rögzített seed): ugyanarra a kérdésre
  ugyanaz a válasz jön. Az API az Ollama nélkül is teljes értékűen működik —
  az AI-végpontok ilyenkor értelmes hibát adnak (elérhetetlen szolgáltatás:
  503, időtúllépés: 504), a `GET /ai/health` pedig hitelesítés nélkül mutatja
  az Ollama és a modell állapotát.
- **RAG tudásbázis (3.4).** A chatbot tudásanyaga (könyvtári szabályzat, GYIK,
  nyitvatartás — minták: `db/knowledge/*.md`) bekezdéshatáron darabolva,
  embeddinggel együtt a `knowledge_chunks` táblába kerül (HNSW index). A
  betöltés forrásonként **idempotens** (újratöltéskor a forrás darabjai
  cserélődnek), és a vektorok a törlés *előtt* számítódnak — modell-kimaradás
  nem viszi el a meglévő tartalmat. Szemantikus keresés forrásmegjelöléssel:
  `GET /knowledge/search`.
- **RAG-chatbot (3.5).** A `POST /ai/chat` a kérdéshez a tudásbázisból kikeresi
  a legrelevánsabb darabokat, és a helyi LLM **számozott forráshivatkozásokkal**
  (`[1]`, `[2]` …) válaszol; a válasz melletti `sources` lista a hivatkozásokat
  feloldhatóvá teszi. A kontextuson kívüli kérdés kezelése **kétrétegű**: ha a
  találatok a `RAG_MIN_SCORE` küszöb alatt maradnak, a rendszer az LLM hívása
  *nélkül*, determinisztikusan hárít (`grounded: false`); küszöb felett a
  rendszerprompt köti a modellt a megadott kontextushoz.
- **Frontend (3.6).** Az ajánlások hasonlósági százalékkal az **olvasói
  profilban** jelennek meg (előzmények híján a felület elmagyarázza, hogy az
  ajánló a kölcsönzési előzményekből épül); a katalógusnézetben kapcsolható
  **„Könyvtári asszisztens”** chat-panel válaszol a tudásbázisból, a válaszok
  alatt forrásmegjelöléssel — a nem megalapozott (ungrounded) válasz borostyán
  színnel jelölve, az LLM-hibák (503/504) a beszélgetésen belül, barátságosan
  jelennek meg. Mindez a felület mind a négy nyelvén (en/hu/fr/de).

```bash
# a tudásbázis feltöltése a minta-forrásokból (db/knowledge/*.md)
docker compose exec api python scripts/load_knowledge.py

# olvasói preferencia-vektor megtekintése és újraszámolása
curl -s "localhost:8000/readers/$READER_ID/preference" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "localhost:8000/readers/$READER_ID/preference/rebuild" -H "Authorization: Bearer $TOKEN"

# tartalom-alapú ajánlások (csak elérhető példányú címek)
curl -s "localhost:8000/readers/$READER_ID/recommendations?available_only=true" \
  -H "Authorization: Bearer $TOKEN"

# RAG-chatbot: tudásbázis-alapú válasz forráshivatkozással
curl -s -X POST localhost:8000/ai/chat \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"question": "Hány napra kölcsönözhetek, és hányszor hosszabbíthatok?"}'
# → {"answer":"... [1] ...","grounded":true,"sources":[{"ref":1,"source":"policy.md",...}]}
```

Meglévő adatbázishoz az idempotens migrációk:
`db/migrations/3.1_reader_preferences.sql` és `db/migrations/3.4_knowledge_base.sql`.

### Webarchívum (4.1–4.6)

Ütemezett webcrawl szabványos **WARC** mentéssel: az archiválandó URL-lista az
`archive_targets` táblában él, az éjszakai háttérfeladat (APScheduler,
`ARCHIVE_CRAWL_HOUR`) az aktív célokat letölti (`httpx`), és futásonként
egyetlen időbélyeges, tömörített WARC állományba írja (`warcio`; warcinfo
fejrekord + válasz-rekordok) az `archive_data` kötetbe. Minden letöltés — a
sikertelen is — az `archive_captures` naplótáblába kerül (HTTP-státusz,
tartalomtípus, WARC-fájl és rekord-azonosító, illetve hibaüzenet); egy hibás
URL nem állítja meg a futást. A nem-2xx válasz is archiválódik — egy 404 is a
webhely hiteles pillanatképe.

A **tartalomkinyerés (4.2)** a WARC-ok fölötti külön menet: a `trafilatura` a
fő szöveget nyeri ki (navigáció, lábléc és reklám nélkül) a metaadatokkal
(szerző, dátum, nyelv …) együtt, amelyek **JSONB**-ben tárolódnak az
`archive_documents` táblában. Letöltésenként egy sor készül
`extracted` / `empty` / `unsupported` kimenetellel, így az újrafuttatás
idempotens; a WARC marad az igazságforrás, a kinyerés később jobb kinyerővel
is megismételhető.

Az **OCR (4.3)** a képi (`image/*`) és PDF letöltéseket alakítja **kereshető
szöveggé** Tesseracttal (`lang='hun'`; a bináris és a magyar nyelvi csomag az
API-image része). A PDF-eknél oldalanként dől el a feldolgozás: a beágyazott
szövegréteg OCR nélkül kerül át, a szkennelt oldal képpé renderelve
(PyMuPDF) Tesseracttal olvasva — így a vegyes, részben szkennelt PDF is jól
jár. Az eredmény ugyanabba az `archive_documents` táblába kerül (`ocr`
státusszal, ha a Tesseract dolgozott).

Az **NLP-feldolgozás (4.4)** a kinyert tartalmakhoz **kulcsszót, entitást és
témát** társít: súlyozott kulcsszavak (KeyBERT, a katalógus embedding-
modelljére építve), névelemek (huspacy magyar modell) és témák (BERTopic) —
mind JSONB-ben. A kulcsszó+entitás dokumentumonként, idempotensen fut; a
témamodell a teljes korpuszon illeszkedik újra minden futáskor (kis
korpuszon kimarad), a témához nem tartozó dokumentum kívülálló marad.

A **metaadat + indexelés (4.5)** teszi az archívumot úgy kereshetővé, mint a
katalógust: az AI-metaadat **Dublin Core** JSONB-vé képződik le (a MARC-import
formátumával megegyezően; a kulcsszavak és témaszavak tárgyszóként, a
hely-entitások térbeli lefedettségként), a dokumentumok pedig a katalóguséval
**azonos vektortérbe** embeddingelődnek (2.3-as pipeline, HNSW index), a
teljes szöveges kereséshez generált, súlyozott `search_vector` készül
(`hungarian_unaccent`, GIN). Az NLP-annotálás után a dokumentum automatikusan
újraindexelődik. Keresés: `GET /archive/search` (FTS, rangsorral) és
`GET /archive/search/semantic` (koszinusz-score) — `CATALOG_READ` joggal, a
4.6 kutatói felület ezekre épül. Az éjszakai menet immár: letöltés → kinyerés
→ OCR → NLP → indexelés.

A **különgyűjteményi keresőfelület (4.6)** a webes felület `/archive`
útvonalán teszi az archívumot a kutató számára kereshetővé, **természetes
nyelven**: az alapmód a szemantikus keresés (a kérdést/leírást a rendszer a
katalóguséval azonos vektortérben értelmezi), a teljes szöveges mód
kiegészítő kapcsoló. A találatok hasonlósági százalékkal jelennek meg; ha az
embedding-modell nem elérhető (503), a felület barátságos jelzést ad, nem
hibát. A dokumentum-nézet (`/archive/:id`) a kinyert szöveget a pipeline
összes hozzá társított metaadatával mutatja: kulcsszó- és téma-címkék,
névelemek, Dublin Core táblázat és link az eredeti URL-re. Ehhez a keresés
mellett a `GET /archive/documents/{id}` dokumentum-nézet is `CATALOG_READ`
joggal érhető el; a kezelő végpontok (cél-CRUD, futtatások, napló,
dokumentum-lista) `USER_MANAGE` joghoz kötöttek:

```bash
# cél felvétele, majd azonnali archív futás
curl -s -X POST localhost:8000/archive/targets \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"url": "https://example.hu/", "title": "Példa webhely"}'
curl -s -X POST localhost:8000/archive/run -H "Authorization: Bearer $TOKEN"
# → {"targets":1,"archived":1,"failed":0,"warc_file":"fluxlib-20260716-...warc.gz"}

# a letöltések naplója
curl -s "localhost:8000/archive/captures" -H "Authorization: Bearer $TOKEN"

# tartalomkinyerés a friss letöltésekből, majd a kinyert dokumentumok
curl -s -X POST localhost:8000/archive/extract/run -H "Authorization: Bearer $TOKEN"
# → {"scanned":1,"extracted":1,"empty":0,"unsupported":0,"missing_warc":0}
curl -s "localhost:8000/archive/documents" -H "Authorization: Bearer $TOKEN"

# a képi/PDF anyagok szövegesítése (OCR)
curl -s -X POST localhost:8000/archive/ocr/run -H "Authorization: Bearer $TOKEN"
# → {"scanned":2,"ocr":1,"text_layer":1,"empty":0,"missing_warc":0}

# kulcsszó + entitás + téma annotálás
curl -s -X POST localhost:8000/archive/nlp/run -H "Authorization: Bearer $TOKEN"
# → {"scanned":3,"annotated":3,"failed":0,"corpus":12,"topics_run":true,"topics_assigned":10}

# Dublin Core + embedding indexelés, majd keresés az archívumban
curl -s -X POST localhost:8000/archive/index/run -H "Authorization: Bearer $TOKEN"
# → {"indexed":3}
curl -s "localhost:8000/archive/search?q=árvíztűrő" -H "Authorization: Bearer $TOKEN"
curl -s "localhost:8000/archive/search/semantic?q=régi árvizek a Tiszán" -H "Authorization: Bearer $TOKEN"
```

Meglévő adatbázishoz az idempotens migrációk: `db/migrations/4.1_web_archive.sql`,
`db/migrations/4.2_content_extraction.sql`, `db/migrations/4.3_ocr.sql`,
`db/migrations/4.4_nlp.sql` és `db/migrations/4.5_archive_index.sql`.

## Tesztek

```bash
cd api && pip install -r requirements.txt && pytest
```

A tesztek élő adatbázis nélkül futnak (a poolt `FakePool`, a hitelesítést
`dependency_overrides` helyettesíti). Lefedettség: security, login/RBAC, olvasók,
katalógus, kölcsönzés, előjegyzés, késedelmi díj, MARC import, audit-napló,
embeddingek és keresés, preferenciák és ajánló, AI/chat, tudásbázis, valamint a
webarchívum, a tartalomkinyerés, az OCR, az NLP és az indexelés/keresés (a
letöltést `httpx.MockTransport`, az OCR- és NLP-motort meg az embeddert
determinisztikus fake helyettesíti; a kinyerés valódi WARC-fixture-ből, az OCR
valódi PyMuPDF-fel épített PDF-ekből fut — hálózat, Tesseract és modellek
nélkül).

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
- [x] 2.4 Szemantikus keresés (HNSW koszinusz-index, `GET /catalog/search/semantic`: lekérdezés-embedding → pgvector hasonlóság)
- [x] 2.5 Hibrid rangsor (`GET /catalog/search/hybrid`: FTS + szemantikus rangsor RRF-fúziója; **2. fázis lezárva**)
- [x] 3.1 Olvasói preferencia-embedding (`readers.preference_embedding`: előzményekből súlyozott, időben lecsengő átlag; `GET /readers/{id}/preference` + rebuild végpontok)
- [x] 3.2 Tartalom-alapú ajánló (`GET /readers/{id}/recommendations`: a preferencia-vektorhoz legközelebbi, még nem ismert címek pgvectorral)
- [x] 3.3 Helyi LLM integráció (Ollama a Compose-ban, determinisztikus `POST /ai/generate` + `GET /ai/health`; 504/503 hibakezelés)
- [x] 3.4 RAG tudásbázis (`knowledge_chunks` + HNSW; darabolás + embedding; `GET /knowledge/search` forrásmegjelöléssel)
- [x] 3.5 RAG-chatbot (`POST /ai/chat`: tudásbázis-alapú válasz forráshivatkozással; kontextuson kívüli kérdés elhárítva)
- [x] 3.6 Frontend: ajánlások + chat (ajánlások az olvasói profilban, chat-panel a katalógusban; **3. fázis lezárva**)
- [x] 4.1 Webcrawl + WARC archiválás (`archive_targets` URL-lista, éjszakai futás + `POST /archive/run`, `warcio` WARC-mentés, `archive_captures` napló)
- [x] 4.2 Tartalomkinyerés (`trafilatura`: fő szöveg + metaadat JSONB-ben az `archive_documents` táblában; `POST /archive/extract/run`, idempotens)
- [x] 4.3 OCR (Tesseract `lang='hun'`: képek + szkennelt/vegyes PDF-ek kereshető szöveggé; PDF-szövegréteg OCR nélkül; `POST /archive/ocr/run`)
- [x] 4.4 NLP-feldolgozás (KeyBERT kulcsszavak + huspacy entitások + BERTopic témák JSONB-ben; `POST /archive/nlp/run`)
- [x] 4.5 Metaadat + indexelés (AI-metaadat → Dublin Core JSONB; embedding a katalógus vektorterébe + FTS `search_vector`; `GET /archive/search` + `/semantic`)
- [x] 4.6 Különgyűjteményi keresőfelület (`/archive`: természetes nyelvű, szemantikus keresés + dokumentum-nézet a teljes AI-metaadattal; **4. fázis lezárva**)

A teljes részfeladat-lista: `Konyvtari_rendszer_feladatlista.md`.

## A fejlesztés következő lépései

A fejlesztés egymásra épülő fázisokban halad. Az **1., 2. és 3. fázis
lezárult**: működő ILS, négyféle keresés, és a teljes AI-réteg — olvasói
preferencia-embedding az előzményekből (3.1), tartalom-alapú
ajánló (3.2), helyi LLM integráció Ollamával (3.3), RAG tudásbázis (3.4),
forrásmegjelöléssel válaszoló RAG-chatbot (3.5), valamint mindezek felülete:
ajánlások az olvasói profilban és chat a katalógusban (3.6).

**4. fázis — Digitális / webarchívum (lezárva).**
A **4.1 — Webcrawl + WARC archiválás** (ütemezett letöltés és szabványos
WARC-mentés naplózással), a **4.2 — Tartalomkinyerés** (tiszta szöveg +
metaadat a WARC-okból, JSONB-ben tárolva), a **4.3 — OCR** (képek és
szkennelt PDF-ek kereshető szöveggé Tesseracttal), a **4.4 —
NLP-feldolgozás** (kulcsszó, entitás és téma a tartalmakhoz), a **4.5 —
Metaadat + indexelés** (Dublin Core + embedding: az archívum ugyanúgy
kereshető, mint a katalógus) és a **4.6 — Különgyűjteményi keresőfelület**
(természetes nyelvű, szemantikus keresés az archívumban, dokumentum-nézettel)
is kész. **Ezzel a teljes feladatlista elkészült** — a további fejlesztés új,
valós igényekből indulhat.

A részletes, függőség-rendezett feladatlista — minden lépésnél a `függ:` és a
`kész, ha:` feltétellel — a `Konyvtari_rendszer_feladatlista.md` fájlban található.
</content>
</invoke>
