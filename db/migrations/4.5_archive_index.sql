-- ============================================================
-- 4.5 — Metaadat + indexelés migráció (Dublin Core + FTS + embedding)
-- Idempotens: meglévő adatbázison futtatható. Új telepítéseknél ezt már a
-- db/schema.sql tartalmazza. Előfeltétel: 4.4_nlp.sql (és a 2.1-es
-- hungarian_unaccent szövegkeresési konfiguráció).
--
-- A dublin_core + embedding feltöltése az alkalmazásrétegben történik:
--   POST /archive/index/run  (az éjszakai feladat is futtatja az NLP után)
--
-- Futtatás (példa):
--   docker compose exec -T db psql -U library -d library < db/migrations/4.5_archive_index.sql
-- ============================================================

ALTER TABLE archive_documents
    ADD COLUMN IF NOT EXISTS dublin_core JSONB,
    ADD COLUMN IF NOT EXISTS embedding   vector(384),
    ADD COLUMN IF NOT EXISTS indexed_at  TIMESTAMPTZ;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'archive_documents' AND column_name = 'search_vector'
    ) THEN
        ALTER TABLE archive_documents
            ADD COLUMN search_vector tsvector
            GENERATED ALWAYS AS (
                setweight(to_tsvector('hungarian_unaccent', coalesce(title, '')), 'A') ||
                setweight(to_tsvector('hungarian_unaccent', coalesce(text, '')),  'C')
            ) STORED;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_archive_documents_search
    ON archive_documents USING GIN (search_vector);
CREATE INDEX IF NOT EXISTS idx_archive_documents_embedding
    ON archive_documents USING hnsw (embedding vector_cosine_ops);
