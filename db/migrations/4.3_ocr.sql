-- ============================================================
-- 4.3 — OCR migráció ('ocr' kimenetel az archive_documents státuszában)
-- Idempotens: meglévő adatbázison futtatható. Új telepítéseknél ezt már a
-- db/schema.sql tartalmazza. Előfeltétel: 4.2_content_extraction.sql.
--
-- A Tesseracttal olvasott képi/szkennelt anyagok 'ocr' státuszt kapnak; a
-- PDF-szövegrétegből átvett szöveg 'extracted' marad. A futtatás:
--   POST /archive/ocr/run  (az éjszakai feladat is futtatja a kinyerés után)
--
-- Futtatás (példa):
--   docker compose exec -T db psql -U library -d library < db/migrations/4.3_ocr.sql
-- ============================================================

ALTER TABLE archive_documents
    DROP CONSTRAINT IF EXISTS archive_documents_status_check;

ALTER TABLE archive_documents
    ADD CONSTRAINT archive_documents_status_check
    CHECK (status IN ('extracted', 'ocr', 'empty', 'unsupported'));
