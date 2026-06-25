-- ============================================================
-- 2.4 — Szemantikus keresés: vektor-hasonlósági index
-- Idempotens: meglévő adatbázison futtatható. Új telepítéseknél ezt már a
-- db/schema.sql tartalmazza.
--
-- A normalizált embeddingeken koszinusz-távolság (`<=>`) szerint keresünk;
-- a HNSW index gyors közelítő legközelebbi-szomszéd lekérdezést ad.
--
-- Futtatás (példa):
--   docker compose exec -T db psql -U postgres -d konyvtar < db/migrations/2.4_semantic_index.sql
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_biblio_embedding ON bibliographic_records
    USING hnsw (embedding vector_cosine_ops);
