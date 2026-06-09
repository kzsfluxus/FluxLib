# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

**FluxLib** (Könyvtári Rendszer) is a realistic, maintainable ILS (Integrated Library System) built with Python/FastAPI, PostgreSQL + pgvector, and a web frontend. Development is AI-phase-structured per `Konyvtari_rendszer_feladatlista.md`.

Current state: Phase 1.1 (skeleton) and 1.2 (DB schema) are complete. Next: **1.3 — Authentication + RBAC**.

## Running the project

```bash
cp .env.example .env      # set DB_PASSWORD
docker compose up --build
```

- API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health
- DB health (confirms seeded roles): http://localhost:8000/health/db → `seeded_roles: 3`

The schema at `db/schema.sql` runs automatically on first DB startup via Docker entrypoint.

## Directory layout (target structure)

```
api/          # FastAPI application (main.py currently at root)
db/
  schema.sql  # PostgreSQL schema + seed (currently at root)
docker-compose.yml
```

> Note: The docker-compose.yml expects `./api/` (for the API build context) and `./db/schema.sql` (mounted into PostgreSQL initdb). These directories need to be created as the project grows from its current flat root layout.

## Architecture

### Stack

- **FastAPI** with `asyncpg` connection pool (created in lifespan, stored at `app.state.pool`)
- **PostgreSQL 16** with extensions: `pgcrypto` (UUIDs), `vector` (pgvector, for Phase 2+ embeddings), `unaccent` (accent-tolerant FTS, Phase 2)
- **Docker Compose**: `db` service (`pgvector/pgvector:pg16`) + `api` service

### Database schema design

Key design decisions baked into the schema:

- **readers vs. users**: `readers` are library members (physical people); `users` are login accounts (staff + optional self-service readers). A `user` may optionally link to a `reader` via `reader_id`.
- **Minor age logic**: `readers.birth_date` is the source of truth. There is no `is_minor` column — age and minor status are computed in the application layer at loan time (age is time-dependent, cannot be a `GENERATED COLUMN`).
- **bibliographic_records vs. book_instances**: Title-level metadata lives in `bibliographic_records` (with `dublin_core JSONB` and `marc_source TEXT` for MARC21); physical copies are `book_instances` with individual `status` and `barcode`.
- **Reservations** are title-level (queue against `bibliographic_record_id`), not instance-level.
- **RBAC**: `roles` → `role_permissions` → `permissions`. Permissions are string codes (`CATALOG_READ`, `CATALOG_WRITE`, `READER_READ`, `READER_WRITE`, `LOAN_MANAGE`, `USER_MANAGE`). Three seeded roles: `admin` (all), `librarian` (catalog + readers + loans), `reader` (read-only self-service).
- **audit_log** uses `BIGINT GENERATED ALWAYS AS IDENTITY` (not UUID) for append-only high-volume logging.

### Planned phases

See `Konyvtari_rendszer_feladatlista.md` for full dependency-ordered task list:
- Phase 1: Core ILS (auth/RBAC, reader CRUD, catalog, loans, overdue fees, MARC21 import, frontend, audit+tests)
- Phase 2: Search (FTS with Hungarian/unaccent, faceted browse, pgvector embeddings, semantic + hybrid ranking)
- Phase 3: AI services (reader preference embeddings, recommendations, local LLM via Ollama, RAG chatbot)
- Phase 4: Digital archive (webcrawl/WARC, OCR, NLP, special collections search)
