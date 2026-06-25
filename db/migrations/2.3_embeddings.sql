-- ============================================================
-- 2.3 — Szemantikus embedding migráció
-- Idempotens: meglévő adatbázison futtatható. Új telepítéseknél ezt már a
-- db/schema.sql tartalmazza.
--
-- A feltöltés az alkalmazásrétegben történik (gyarapításkor automatikusan +
-- visszamenőleges backfill: POST /catalog/embeddings/backfill vagy
-- scripts/backfill_embeddings.py).
--
-- Futtatás (példa):
--   docker compose exec -T db psql -U postgres -d konyvtar < db/migrations/2.3_embeddings.sql
-- ============================================================

CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE bibliographic_records
    ADD COLUMN IF NOT EXISTS embedding vector(384);
