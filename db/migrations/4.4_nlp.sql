-- ============================================================
-- 4.4 — NLP-feldolgozás migráció (kulcsszó, entitás, téma)
-- Idempotens: meglévő adatbázison futtatható. Új telepítéseknél ezt már a
-- db/schema.sql tartalmazza. Előfeltétel: 4.2_content_extraction.sql.
--
-- Az annotációkat az alkalmazásréteg tölti fel:
--   POST /archive/nlp/run  (az éjszakai feladat is futtatja az OCR után)
--
-- Futtatás (példa):
--   docker compose exec -T db psql -U library -d library < db/migrations/4.4_nlp.sql
-- ============================================================

ALTER TABLE archive_documents
    ADD COLUMN IF NOT EXISTS keywords JSONB,
    ADD COLUMN IF NOT EXISTS entities JSONB,
    ADD COLUMN IF NOT EXISTS topic    JSONB,
    ADD COLUMN IF NOT EXISTS nlp_at   TIMESTAMPTZ;
