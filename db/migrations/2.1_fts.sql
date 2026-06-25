-- ============================================================
-- 2.1 — Teljes szöveges keresés (FTS) migráció
-- Idempotens: meglévő adatbázison futtatható, ahol a schema.sql még a
-- 2.1 előtti állapotot hozta létre. Új telepítéseknél ezt már a
-- db/schema.sql tartalmazza, ezt a szkriptet futtatni nem kell.
--
-- Futtatás (példa):
--   docker compose exec -T db psql -U postgres -d konyvtar < db/migrations/2.1_fts.sql
-- ============================================================

CREATE EXTENSION IF NOT EXISTS unaccent;

-- Magyar + ékezet-toleráns szövegkeresési konfiguráció.
-- A CREATE TEXT SEARCH CONFIGURATION nem ismeri az IF NOT EXISTS-et, ezért
-- DO-blokkban, a katalógusból ellenőrizve hozzuk létre (újrafuttatható).
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_ts_config WHERE cfgname = 'hungarian_unaccent'
    ) THEN
        CREATE TEXT SEARCH CONFIGURATION hungarian_unaccent ( COPY = hungarian );
        ALTER TEXT SEARCH CONFIGURATION hungarian_unaccent
            ALTER MAPPING FOR hword, hword_part, word
            WITH unaccent, hungarian_stem;
    END IF;
END
$$;

-- Súlyozott keresési vektor (cím A, szerző B, leírás C).
ALTER TABLE bibliographic_records
    ADD COLUMN IF NOT EXISTS search_vector tsvector
    GENERATED ALWAYS AS (
        setweight(to_tsvector('hungarian_unaccent', coalesce(title, '')),       'A') ||
        setweight(to_tsvector('hungarian_unaccent', coalesce(author, '')),      'B') ||
        setweight(to_tsvector('hungarian_unaccent', coalesce(description, '')), 'C')
    ) STORED;

CREATE INDEX IF NOT EXISTS idx_biblio_search
    ON bibliographic_records USING GIN (search_vector);
