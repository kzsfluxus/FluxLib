-- ============================================================
-- 4.2 — Tartalomkinyerés migráció (kinyert szöveg + metaadat)
-- Idempotens: meglévő adatbázison futtatható. Új telepítéseknél ezt már a
-- db/schema.sql tartalmazza. Előfeltétel: 4.1_web_archive.sql.
--
-- A WARC-okból kinyert fő szöveg + trafilatura-metaadat (JSONB), egy sor
-- letöltésenként. A WARC marad az igazságforrás: a kinyerés bármikor
-- újrafuttatható (POST /archive/extract/run).
--
-- Futtatás (példa):
--   docker compose exec -T db psql -U library -d library < db/migrations/4.2_content_extraction.sql
-- ============================================================

CREATE TABLE IF NOT EXISTS archive_documents (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    capture_id   BIGINT UNIQUE NOT NULL REFERENCES archive_captures(id) ON DELETE CASCADE,
    url          TEXT NOT NULL,
    title        TEXT,
    text         TEXT,
    metadata     JSONB,
    status       VARCHAR(20) NOT NULL
        CHECK (status IN ('extracted', 'empty', 'unsupported')),
    extracted_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_archive_documents_status ON archive_documents(status);
