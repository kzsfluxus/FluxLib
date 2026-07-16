-- ============================================================
-- Könyvtári Rendszer — 1. fázis adatbázis-séma (PostgreSQL)
-- Egyetlen adatbázis: relációs + (később) vektor + JSONB + FTS.
-- ============================================================

-- Kiterjesztések. Az `unaccent` a 2.1 FTS-hez aktívan használt; a `vector`
-- a 2.3 embeddingekhez készül, de már most engedélyezzük az egységes sémáért.
CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS vector;     -- pgvector (2.3 fázis: embeddingek)
CREATE EXTENSION IF NOT EXISTS unaccent;   -- 2.1: ékezet-toleráns FTS

-- ------------------------------------------------------------
-- Jogosultságkezelés (RBAC)
-- ------------------------------------------------------------
CREATE TABLE roles (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(50) UNIQUE NOT NULL,   -- 'admin', 'librarian', 'reader'
    description TEXT
);

CREATE TABLE permissions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code        VARCHAR(100) UNIQUE NOT NULL,  -- pl. 'CATALOG_WRITE', 'LOAN_MANAGE'
    description TEXT
);

CREATE TABLE role_permissions (
    role_id       UUID NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_id UUID NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_id)
);

-- ------------------------------------------------------------
-- Olvasók (könyvtári tagok)
-- A kiskorúság NEM tárolt mező: a birth_date a forrás, az életkort és a
-- kiskorú-státuszt az alkalmazásréteg számítja kölcsönzéskor (az életkor
-- időfüggő, ezért nem tehető immutable generated column-ba).
-- ------------------------------------------------------------
CREATE TABLE readers (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name         VARCHAR(255) NOT NULL,
    birth_date        DATE,
    email             VARCHAR(255),
    phone             VARCHAR(50),
    address           TEXT,
    membership_status VARCHAR(30) NOT NULL DEFAULT 'active'   -- active, suspended, expired
        CHECK (membership_status IN ('active', 'suspended', 'expired')),
    guardian_id       UUID REFERENCES readers(id),            -- kezes (kiskorúnál)
    registered_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------
-- Olvasói preferencia-embedding (3.1)
-- A kölcsönzési/előjegyzési előzményekből aggregált, normalizált
-- preferencia-vektor (súlyozott átlag, időbeli lecsengéssel) — az
-- alkalmazásréteg (preferences.py) számítja és frissíti. Index nem
-- kell: a 3.2 ajánló a *könyveket* keresi az olvasó vektorával, nem
-- fordítva (arra az idx_biblio_embedding szolgál).
-- ------------------------------------------------------------
ALTER TABLE readers
    ADD COLUMN preference_embedding vector(384),
    ADD COLUMN preference_updated_at TIMESTAMPTZ;

-- ------------------------------------------------------------
-- Felhasználók (bejelentkező fiókok: személyzet és opcionálisan önkiszolgáló olvasók)
-- ------------------------------------------------------------
CREATE TABLE users (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username      VARCHAR(255) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    email         VARCHAR(255) UNIQUE,
    role_id       UUID NOT NULL REFERENCES roles(id),
    reader_id     UUID REFERENCES readers(id),   -- önkiszolgáló olvasói kapcsolat (opcionális)
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------
-- Telephelyek (több telephelyes logika)
-- ------------------------------------------------------------
CREATE TABLE branches (
    id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name    VARCHAR(255) NOT NULL,
    address TEXT
);

-- ------------------------------------------------------------
-- Bibliográfiai rekord (cím szintű leírás)
-- A Dublin Core rugalmas metaadat JSONB-ben; az eredeti MARC megőrizve.
-- A teljes szöveges kereséshez tartozó `search_vector` oszlopot a tábla után
-- adjuk hozzá (2.1); az embedding VECTOR a 2.3 fázisban kerül ide.
-- ------------------------------------------------------------
CREATE TABLE bibliographic_records (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title            TEXT NOT NULL,
    author           TEXT,
    publisher        TEXT,
    publication_year INTEGER,
    isbn             VARCHAR(20),
    language         VARCHAR(10),
    description      TEXT,
    dublin_core      JSONB,        -- szabványos, rugalmas metaadat
    marc_source      TEXT,         -- eredeti MARC21 rekord (opcionális, import esetén)
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------
-- Könyvpéldányok (fizikai darabok)
-- ------------------------------------------------------------
CREATE TABLE book_instances (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    bibliographic_record_id  UUID NOT NULL REFERENCES bibliographic_records(id) ON DELETE RESTRICT,
    barcode                  VARCHAR(255) UNIQUE NOT NULL,
    branch_id                UUID REFERENCES branches(id),
    status                   VARCHAR(30) NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'on_loan', 'reserved', 'withdrawn', 'lost')),
    condition                VARCHAR(30)   -- new, good, worn, damaged
        CHECK (condition IS NULL OR condition IN ('new', 'good', 'worn', 'damaged')),
    acquired_at              DATE
);

-- ------------------------------------------------------------
-- Teljes szöveges keresés (FTS, 2.1)
-- Magyar szótövezés + ékezet-tolerancia egyetlen szövegkeresési
-- konfigurációval (hungarian_unaccent): a beépített `hungarian` config
-- másolata, ahol a tokenek elé az `unaccent` szótár kerül. Így az
-- "árvíztűrő" és az "arvizturo" ugyanarra a lexémára normalizálódik.
--
-- Fontos: az `unaccent()` függvény önmagában csak STABLE, ezért nem
-- használható generated column / funkcionális index kifejezésben. A
-- `to_tsvector(regconfig, ...)` viszont IMMUTABLE — még akkor is, ha a
-- konfiguráció unaccent szótárat tartalmaz —, így a generált oszlop legális.
-- ------------------------------------------------------------
CREATE TEXT SEARCH CONFIGURATION hungarian_unaccent ( COPY = hungarian );
ALTER TEXT SEARCH CONFIGURATION hungarian_unaccent
    ALTER MAPPING FOR hword, hword_part, word
    WITH unaccent, hungarian_stem;

-- Súlyozott keresési vektor: a cím a legfontosabb (A), a szerző másodlagos
-- (B), a leírás harmadlagos (C). A ts_rank ezeket veszi figyelembe rangsorkor.
ALTER TABLE bibliographic_records
    ADD COLUMN search_vector tsvector
    GENERATED ALWAYS AS (
        setweight(to_tsvector('hungarian_unaccent', coalesce(title, '')),       'A') ||
        setweight(to_tsvector('hungarian_unaccent', coalesce(author, '')),      'B') ||
        setweight(to_tsvector('hungarian_unaccent', coalesce(description, '')), 'C')
    ) STORED;

CREATE INDEX idx_biblio_search ON bibliographic_records USING GIN (search_vector);

-- ------------------------------------------------------------
-- Szemantikus embedding (2.3) + hasonlósági index (2.4)
-- Többnyelvű mondat-embedding (sentence-transformers,
-- paraphrase-multilingual-MiniLM-L12-v2 → 384 dimenzió). Az alkalmazásréteg
-- tölti fel (gyarapításkor + visszamenőleges backfill). A vektorok
-- normalizáltak, ezért koszinusz-távolság (`<=>`) szerint keresünk; a HNSW
-- index gyors közelítő legközelebbi-szomszéd keresést ad (2.4).
-- ------------------------------------------------------------
ALTER TABLE bibliographic_records
    ADD COLUMN embedding vector(384);

CREATE INDEX idx_biblio_embedding ON bibliographic_records
    USING hnsw (embedding vector_cosine_ops);

-- ------------------------------------------------------------
-- Kölcsönzések
-- ------------------------------------------------------------
CREATE TABLE loans (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    book_instance_id UUID NOT NULL REFERENCES book_instances(id),
    reader_id        UUID NOT NULL REFERENCES readers(id),
    branch_id        UUID REFERENCES branches(id),    -- hol történt a tranzakció
    loan_date        TIMESTAMPTZ NOT NULL DEFAULT now(),
    due_date         TIMESTAMPTZ NOT NULL,
    return_date      TIMESTAMPTZ,
    renewed_count    INTEGER NOT NULL DEFAULT 0,
    overdue_fee      NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    fee_paid         BOOLEAN NOT NULL DEFAULT FALSE,
    is_returned      BOOLEAN NOT NULL DEFAULT FALSE
);

-- ------------------------------------------------------------
-- Előjegyzések (cím szintű sorban állás)
-- ------------------------------------------------------------
CREATE TABLE reservations (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    bibliographic_record_id UUID NOT NULL REFERENCES bibliographic_records(id),
    reader_id               UUID NOT NULL REFERENCES readers(id),
    reserved_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    status                  VARCHAR(30) NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'ready', 'fulfilled', 'cancelled', 'expired')),
    queue_position          INTEGER
);

-- ------------------------------------------------------------
-- RAG tudásbázis (3.4)
-- Szabályzat / GYIK / nyitvatartás szövegei darabolva (chunk) és
-- embeddingelve — a 3.5 chatbot forrásmegjelöléses válaszainak alapja.
-- A `source` a dokumentum azonosítója (pl. fájlnév): újratöltéskor a
-- forrás régi darabjai törlődnek, így az ingest idempotens.
-- ------------------------------------------------------------
CREATE TABLE knowledge_chunks (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source      VARCHAR(255) NOT NULL,   -- dokumentum-azonosító (pl. 'gyik.md')
    title       VARCHAR(255),            -- emberi olvasható forráscím
    chunk_index INTEGER NOT NULL,        -- a darab sorszáma a forráson belül
    content     TEXT NOT NULL,
    embedding   vector(384),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source, chunk_index)
);

CREATE INDEX idx_knowledge_embedding ON knowledge_chunks
    USING hnsw (embedding vector_cosine_ops);

-- ------------------------------------------------------------
-- Webarchívum (4.1)
-- Az archiválandó URL-lista (célok) + a letöltések naplója. A tényleges
-- tartalom szabványos WARC állományokban él a fájlrendszeren (archive_data
-- kötet); az adatbázis csak a célokat és a futások naplóját tárolja. A
-- `warc_file` fájlnév (nem teljes útvonal): a könyvtár telepítési beállítás
-- (ARCHIVE_DIR), nem adat. Cél törlésekor a naplósorok megmaradnak
-- (SET NULL + denormalizált url).
-- ------------------------------------------------------------
CREATE TABLE archive_targets (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    url        TEXT UNIQUE NOT NULL,
    title      VARCHAR(255),                     -- emberi olvasható megnevezés
    is_active  BOOLEAN NOT NULL DEFAULT TRUE,    -- szüneteltethető a napló megtartásával
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE archive_captures (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    target_id      UUID REFERENCES archive_targets(id) ON DELETE SET NULL,
    url            TEXT NOT NULL,                -- a cél URL a futáskor (denormalizált)
    status         VARCHAR(20) NOT NULL
        CHECK (status IN ('success', 'failed')),
    http_status    INTEGER,                      -- a szerver válasza (a 404 is archiválódik)
    content_type   VARCHAR(255),
    content_length BIGINT,
    warc_file      VARCHAR(255),                 -- melyik WARC állományba került
    warc_record_id VARCHAR(100),                 -- WARC-Record-ID az állományon belül
    error          TEXT,                         -- hibaüzenet sikertelen letöltésnél
    captured_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_archive_captures_target ON archive_captures(target_id, captured_at DESC);
CREATE INDEX idx_archive_captures_time   ON archive_captures(captured_at DESC);

-- ------------------------------------------------------------
-- Tartalomkinyerés (4.2) + OCR (4.3)
-- A WARC-okból kinyert fő szöveg + metaadat (trafilatura), JSONB-ben —
-- egy sor letöltésenként (UNIQUE capture_id → az újrafuttatás idempotens).
-- A státusz a kimenetelt rögzíti: 'extracted' (van szöveg — HTML-ből vagy
-- PDF-szövegrétegből), 'ocr' (Tesseracttal olvasott képi/szkennelt anyag,
-- 4.3), 'empty' (nincs kinyerhető tartalom), 'unsupported' (se HTML, se
-- OCR-ezhető) — így az újrafuttatás nem dolgozza fel őket újra. A WARC marad
-- az igazságforrás: a kinyerés bármikor megismételhető (a sor törlése után)
-- jobb kinyerővel is.
-- ------------------------------------------------------------
CREATE TABLE archive_documents (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    capture_id   BIGINT UNIQUE NOT NULL REFERENCES archive_captures(id) ON DELETE CASCADE,
    url          TEXT NOT NULL,
    title        TEXT,
    text         TEXT,          -- tiszta fő szöveg (navigáció/lábléc nélkül)
    metadata     JSONB,         -- trafilatura/OCR metaadat (author, date, ocr_pages, …)
    status       VARCHAR(20) NOT NULL
        CHECK (status IN ('extracted', 'ocr', 'empty', 'unsupported')),
    extracted_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_archive_documents_status ON archive_documents(status);

-- ------------------------------------------------------------
-- NLP-feldolgozás (4.4)
-- A kinyert szövegekhez társított annotációk, JSONB-ben:
--   keywords — súlyozott kulcsszavak (KeyBERT): [{"keyword", "score"}, …]
--   entities — névelem-annotációk (huspacy NER): [{"text", "label"}, …]
--   topic    — BERTopic-téma: {"id", "label", "words"} (NULL = kívülálló)
-- Az nlp_at a dokumentumonkénti (kulcsszó+entitás) menet jelzője — az
-- újrafuttatás idempotens. A téma korpusz-szintű: a témamodell minden
-- futáskor a teljes szövegállományon illeszkedik újra, és az összes
-- dokumentum topic mezőjét frissíti (a témák a korpusszal együtt változnak).
-- ------------------------------------------------------------
ALTER TABLE archive_documents
    ADD COLUMN keywords JSONB,
    ADD COLUMN entities JSONB,
    ADD COLUMN topic    JSONB,
    ADD COLUMN nlp_at   TIMESTAMPTZ;

-- ------------------------------------------------------------
-- Metaadat + indexelés (4.5)
-- Az archivált tartalmak ugyanúgy kereshetők, mint a katalógus:
--   dublin_core — az AI-metaadat (trafilatura + NLP) DCMI-leképezése,
--     a MARC-import dublin_core-jával azonos formában (listák, JSONB);
--   embedding   — a 2.3-as pipeline modellje (384 dim), HNSW koszinusz-index;
--   search_vector — generált, súlyozott tsvector (cím > szöveg) a 2.1-es
--     hungarian_unaccent konfigurációval, GIN indexszel.
-- Az indexed_at az indexelő menet jelzője; az NLP-annotálás után (nlp_at >
-- indexed_at) a dokumentum újraindexelődik, hogy a kulcsszavak a Dublin
-- Core-ba kerüljenek.
-- ------------------------------------------------------------
ALTER TABLE archive_documents
    ADD COLUMN dublin_core JSONB,
    ADD COLUMN embedding   vector(384),
    ADD COLUMN indexed_at  TIMESTAMPTZ;

ALTER TABLE archive_documents
    ADD COLUMN search_vector tsvector
    GENERATED ALWAYS AS (
        setweight(to_tsvector('hungarian_unaccent', coalesce(title, '')), 'A') ||
        setweight(to_tsvector('hungarian_unaccent', coalesce(text, '')),  'C')
    ) STORED;

CREATE INDEX idx_archive_documents_search    ON archive_documents USING GIN (search_vector);
CREATE INDEX idx_archive_documents_embedding ON archive_documents
    USING hnsw (embedding vector_cosine_ops);

-- ------------------------------------------------------------
-- Audit-napló (lényeges műveletek)
-- ------------------------------------------------------------
CREATE TABLE audit_log (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_user_id UUID REFERENCES users(id),
    action        VARCHAR(100) NOT NULL,    -- pl. 'LOAN_CREATE', 'READER_UPDATE'
    entity_type   VARCHAR(50),
    entity_id     UUID,
    details       JSONB,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================
-- Indexek
-- ============================================================
CREATE INDEX idx_book_instances_record   ON book_instances(bibliographic_record_id);
CREATE INDEX idx_book_instances_status   ON book_instances(status);
CREATE INDEX idx_loans_reader            ON loans(reader_id);
CREATE INDEX idx_loans_instance          ON loans(book_instance_id);
CREATE INDEX idx_loans_overdue_scan      ON loans(is_returned, due_date);  -- éjszakai díjszámításhoz
CREATE INDEX idx_reservations_record     ON reservations(bibliographic_record_id, status);
CREATE INDEX idx_biblio_isbn             ON bibliographic_records(isbn);

-- ============================================================
-- Kezdő seed: szerepkörök, jogosultságok, hozzárendelés
-- ============================================================
INSERT INTO roles (name, description) VALUES
    ('admin',     'Teljes hozzáférés, rendszer-adminisztráció'),
    ('librarian', 'Katalógus, olvasók és kölcsönzés kezelése'),
    ('reader',    'Önkiszolgáló: keresés, saját profil, előjegyzés');

INSERT INTO permissions (code, description) VALUES
    ('CATALOG_READ',  'Katalógus olvasása'),
    ('CATALOG_WRITE', 'Katalógus szerkesztése'),
    ('READER_READ',   'Olvasói adatok olvasása'),
    ('READER_WRITE',  'Olvasói adatok szerkesztése'),
    ('LOAN_MANAGE',   'Kölcsönzési műveletek'),
    ('USER_MANAGE',   'Felhasználók és szerepkörök kezelése');

-- admin: minden jogosultság
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r CROSS JOIN permissions p
WHERE r.name = 'admin';

-- librarian: katalógus + olvasó + kölcsönzés
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r JOIN permissions p ON p.code IN
    ('CATALOG_READ', 'CATALOG_WRITE', 'READER_READ', 'READER_WRITE', 'LOAN_MANAGE')
WHERE r.name = 'librarian';

-- reader: olvasás + saját olvasói adat
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r JOIN permissions p ON p.code IN ('CATALOG_READ', 'READER_READ')
WHERE r.name = 'reader';
