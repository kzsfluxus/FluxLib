-- ============================================================
-- 3.4 — RAG tudásbázis migráció
-- Idempotens: meglévő adatbázison futtatható. Új telepítéseknél ezt már a
-- db/schema.sql tartalmazza.
--
-- A tartalom betöltése az alkalmazásrétegben történik:
--   POST /knowledge/documents  (USER_MANAGE), vagy
--   scripts/load_knowledge.py  (a db/knowledge/*.md fájlokból).
--
-- Futtatás (példa):
--   docker compose exec -T db psql -U postgres -d konyvtar < db/migrations/3.4_knowledge_base.sql
-- ============================================================

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source      VARCHAR(255) NOT NULL,
    title       VARCHAR(255),
    chunk_index INTEGER NOT NULL,
    content     TEXT NOT NULL,
    embedding   vector(384),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_embedding ON knowledge_chunks
    USING hnsw (embedding vector_cosine_ops);
