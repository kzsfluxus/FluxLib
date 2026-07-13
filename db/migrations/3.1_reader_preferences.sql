-- ============================================================
-- 3.1 — Olvasói preferencia-embedding migráció
-- Idempotens: meglévő adatbázison futtatható. Új telepítéseknél ezt már a
-- db/schema.sql tartalmazza.
--
-- A vektort az alkalmazásréteg (preferences.py) számítja a kölcsönzési /
-- előjegyzési előzményekből: frissül kölcsönzéskor és előjegyzéskor, illetve
-- kézzel a POST /readers/{id}/preference/rebuild (egy olvasó) vagy a
-- POST /readers/preferences/rebuild (mindenki) végponttal.
--
-- Futtatás (példa):
--   docker compose exec -T db psql -U postgres -d konyvtar < db/migrations/3.1_reader_preferences.sql
-- ============================================================

CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE readers
    ADD COLUMN IF NOT EXISTS preference_embedding vector(384),
    ADD COLUMN IF NOT EXISTS preference_updated_at TIMESTAMPTZ;
