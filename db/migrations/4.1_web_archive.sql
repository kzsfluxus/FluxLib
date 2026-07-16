-- ============================================================
-- 4.1 — Webarchívum migráció (célok + letöltési napló)
-- Idempotens: meglévő adatbázison futtatható. Új telepítéseknél ezt már a
-- db/schema.sql tartalmazza.
--
-- A tényleges tartalom szabványos WARC állományokban él a fájlrendszeren
-- (ARCHIVE_DIR / archive_data kötet); az adatbázis csak a célokat és a
-- futások naplóját tárolja.
--
-- Futtatás (példa):
--   docker compose exec -T db psql -U library -d library < db/migrations/4.1_web_archive.sql
-- ============================================================

CREATE TABLE IF NOT EXISTS archive_targets (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    url        TEXT UNIQUE NOT NULL,
    title      VARCHAR(255),
    is_active  BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS archive_captures (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    target_id      UUID REFERENCES archive_targets(id) ON DELETE SET NULL,
    url            TEXT NOT NULL,
    status         VARCHAR(20) NOT NULL
        CHECK (status IN ('success', 'failed')),
    http_status    INTEGER,
    content_type   VARCHAR(255),
    content_length BIGINT,
    warc_file      VARCHAR(255),
    warc_record_id VARCHAR(100),
    error          TEXT,
    captured_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_archive_captures_target ON archive_captures(target_id, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_archive_captures_time   ON archive_captures(captured_at DESC);
