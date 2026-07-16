# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

**FluxLib** (Könyvtári Rendszer) is a realistic, maintainable ILS (Integrated Library System) built with Python/FastAPI, PostgreSQL + pgvector, and a web frontend. Development is AI-phase-structured per `Konyvtari_rendszer_feladatlista.md`.

Current state: Phase 1.1 (skeleton), 1.2 (DB schema), 1.3 (auth + RBAC: JWT, argon2, `require_permission`), 1.4 (reader CRUD + minor/guardian logic), 1.5 (catalog: bibliographic records + book instances CRUD), 1.6 (loans: borrow/return/renew + reservations), 1.7 (overdue fees: nightly APScheduler job + manual `POST /loans/overdue/run`), 1.8 (MARC21 import: pymarc → bib records + instances, Dublin Core, `POST /catalog/import/marc`), 1.9 (web frontend: Vue 3 + Vite + Tailwind + vue-i18n, en/hu/fr/de), and 1.10 (audit log: best-effort `record_audit` on key operations + `GET /audit` under `USER_MANAGE`; audit tests; `scripts/deploy_check.sh` clean-Compose verification) are complete. **Phase 1 is closed.** Phase 2 has begun: 2.1 (full-text search: `hungarian_unaccent` text-search config, weighted generated `search_vector` tsvector + GIN index, ranked accent-tolerant `GET /catalog/search`; idempotent migration in `db/migrations/`; frontend Catalog search wired to the endpoint), 2.2 (faceted browse: `GET /catalog/browse` filters by author / publication_year / language / availability + optional FTS `q`, returns results + total + facet buckets with counts, each facet computed excluding its own dimension; frontend Catalog facet sidebar), and 2.3 (embedding pipeline: `embedding vector(384)` column, `sentence-transformers` multilingual model in `embeddings.py` with lazy load + best-effort `update_record_embedding`; embeddings generated on record create/update + MARC import; `POST /catalog/embeddings/backfill` + `scripts/backfill_embeddings.py` for backfill), 2.4 (semantic search: HNSW cosine index `idx_biblio_embedding`, `GET /catalog/search/semantic` = query embedding → pgvector `<=>` similarity, ranked by score), and 2.5 (hybrid search: `GET /catalog/search/hybrid` fuses the FTS and semantic rankings with Reciprocal Rank Fusion; frontend Catalog mode selector browse/semantic/hybrid) are complete. **Phase 2 is closed.** Phase 3 has begun: 3.1 (reader preference embeddings: `readers.preference_embedding vector(384)` = recency-decayed weighted mean of loan/reservation record embeddings, unit-normalized, in `preferences.py`; best-effort refresh on borrow/reserve; `GET /readers/{id}/preference` + per-reader and batch rebuild endpoints) 3.2 (content-based recommender: `GET /readers/{id}/recommendations` = nearest catalog titles to the preference vector by pgvector cosine, excluding ever-borrowed and actively-reserved titles, optional `available_only`), 3.3 (local LLM: `ollama` Compose service, `llm.py` httpx client with deterministic generation + typed errors, `POST /ai/generate` test prompt under `USER_MANAGE`, unauthenticated `GET /ai/health`; timeout → 504, unreachable → 503), 3.4 (RAG knowledge base: `knowledge_chunks` table + HNSW cosine index, paragraph-boundary chunking in `knowledge.py`, per-source idempotent ingest via `POST /knowledge/documents` or `scripts/load_knowledge.py` from `db/knowledge/*.md`, semantic `GET /knowledge/search` with source attribution), 3.5 (RAG chatbot: `POST /ai/chat` = question embedding → top-K relevant chunks → local LLM answer with numbered source references; out-of-context questions declined deterministically below the `RAG_MIN_SCORE` threshold without calling the LLM, `grounded: false`), and 3.6 (frontend: content-based recommendations with similarity % in the patron profile — best-effort load, empty state explains it builds from history; toggleable "Library assistant" `ChatPanel` in the Catalog view — source citations under answers, ungrounded answers in amber, 503/504 reported inside the conversation; i18n keys in all four locales) are complete. **Phase 3 is closed.** Phase 4 (digital/web archive) has begun on real demand: 4.1 (webcrawl + WARC archiving: `archive_targets` URL list + `archive_captures` crawl log tables, `archive.py` httpx fetch → single timestamped `warcio` WARC.gz per run in the `archive_data` volume; nightly APScheduler job at `ARCHIVE_CRAWL_HOUR` + manual `POST /archive/run`; target CRUD + capture log under `/archive`, all `USER_MANAGE`) and 4.2 (content extraction: `extract.py` re-reads WARCs and runs `trafilatura` → main text + metadata JSONB in `archive_documents`, one row per capture with outcome status `extracted`/`empty`/`unsupported`; idempotent `POST /archive/extract/run` also chained after the nightly crawl; `GET /archive/documents` (+`/{id}`)) are complete.

## Running the project

```bash
cp .env.example .env      # set DB_PASSWORD
docker compose up --build
```

- Web frontend (Vue SPA): http://localhost:8080
- API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health
- DB health (confirms seeded roles): http://localhost:8000/health/db → `seeded_roles: 3`
- AI health (Ollama + model status): http://localhost:8000/ai/health — pulling the model is a one-time manual step: `docker compose exec ollama ollama pull llama3.2`

Frontend dev (outside Docker): `cd frontend && npm install && npm run dev` (Vite proxies `/api` → `localhost:8000`). Locale parity check: `python3 frontend/i18n/check_keys.py`.

The schema at `db/schema.sql` runs automatically on first DB startup via Docker entrypoint.

Deployment check (1.10): `scripts/deploy_check.sh` (add `--down` to tear down at the end) builds the images, runs the test suite inside the API image, then brings the stack up from an empty DB volume and verifies `/health` + `/health/db` (`seeded_roles: 3`).

## Directory layout (target structure)

```
api/                 # FastAPI application
  main.py            # app, lifespan (pool + admin bootstrap + nightly fee scheduler), health
  db.py              # asyncpg pool: create_pool() + get_pool() dependency
  security.py        # argon2 hashing + JWT encode/decode (no FastAPI/DB deps)
  deps.py            # get_current_user (401) + require_permission(code) (403)
  fees.py            # overdue-fee logic: compute_overdue_fee + apply_overdue_fees (1.7)
  marc.py            # MARC21 → bib/instances mapping + Dublin Core (pymarc, 1.8)
  audit.py           # audit log: best-effort record_audit + action constants (1.10)
  embeddings.py      # semantic embeddings: sentence-transformers (lazy), best-effort update + backfill (2.3)
  preferences.py     # reader preference vector: recency-decayed weighted aggregation (3.1)
  llm.py             # local LLM: Ollama httpx client, prompt template, typed errors (3.3)
  knowledge.py       # RAG knowledge base: chunking + idempotent ingest + semantic search (3.4)
  rag.py             # RAG chatbot logic: relevance threshold, numbered context, system prompt (3.5)
  archive.py         # web archive: httpx fetch + warcio WARC writing + capture log (4.1)
  extract.py         # content extraction: trafilatura main text + metadata from WARCs (4.2)
  routers/auth.py    # POST /auth/login, GET /auth/me, GET /auth/protected (demo)
  routers/readers.py       # reader CRUD + minor/guardian validation (1.4)
  routers/catalog.py       # bib CRUD (1.5) + /search FTS (2.1) + /browse facets (2.2) + /search/semantic (2.4) + /search/hybrid (2.5)
  routers/marc_import.py   # POST /catalog/import/marc — .mrc upload → catalog (1.8)
  routers/loans.py         # borrow / return / renew (1.6) + POST /overdue/run (1.7)
  routers/reservations.py  # title-level reservations queue (1.6)
  routers/preferences.py   # GET /readers/{id}/preference + rebuild endpoints (3.1)
  routers/recommendations.py  # GET /readers/{id}/recommendations — content-based recommender (3.2)
  routers/ai.py            # POST /ai/generate (USER_MANAGE) + GET /ai/health (3.3)
  routers/knowledge.py     # knowledge base: ingest/list/delete + semantic /search (3.4)
  routers/chat.py          # POST /ai/chat — RAG chatbot with source references (3.5)
  routers/archive.py       # web archive: target CRUD + /run + captures (4.1) + /extract/run + documents (4.2)
  routers/audit.py         # GET /audit — query the audit log (USER_MANAGE, 1.10)
  conftest.py        # FakePool + dependency-override fixtures (tests run without DB)
  tests/             # pytest: security, login/RBAC, readers, catalog, loans, reservations, fees, marc, audit, embeddings, preferences, recommendations, ai, knowledge, chat, archive, extract
  Dockerfile, requirements.txt
db/
  schema.sql         # PostgreSQL schema + seed (auto-loaded on first DB startup)
  migrations/        # idempotent migrations for existing DBs (e.g. 2.1_fts.sql)
  sample/sample.mrc  # sample MARC21 file for import testing (1.8)
  knowledge/         # sample RAG source documents: policy, FAQ, opening hours (3.4)
scripts/
  deploy_check.sh    # deployment check: clean Compose startup + tests (1.10)
  backfill_embeddings.py  # backfill missing record embeddings (2.3)
  load_knowledge.py  # ingest db/knowledge/*.md into the RAG knowledge base (3.4)
frontend/            # Vue 3 + Vite + TypeScript + Tailwind SPA (1.9)
  i18n/locales/      # en/hu/fr/de translations (source of truth; check_keys.py enforces parity)
  src/
    api/             # fetch client (/api prefix + JWT) + types + circulation + ai helpers (3.6)
    stores/auth.ts   # pinia: token + current user
    i18n.ts          # vue-i18n setup (loads ../i18n/locales/*, en fallback, localStorage)
    router.ts        # vue-router + auth guard
    views/           # Login, Catalog(+record), Patrons(+detail), Circulation
    components/       # AppHeader, LanguageSwitcher, StatusBadge, ActiveLoansTable, ChatPanel (3.6)
  Dockerfile, nginx.conf  # build → nginx serving dist, proxying /api → api:8000
docker-compose.yml   # db + api + web (frontend on :8080); archive_data volume for WARC files (4.1)
.env.example         # DB_PASSWORD, JWT_SECRET, BOOTSTRAP_ADMIN_*, OVERDUE_FEE_*, EMBEDDING_MODEL, PREFERENCE_HALF_LIFE_DAYS, OLLAMA_*, KNOWLEDGE_CHUNK_CHARS, RAG_*, ARCHIVE_*
```

## Architecture

### Stack

- **FastAPI** with `asyncpg` connection pool (created in lifespan, stored at `app.state.pool`)
- **PostgreSQL 16** with extensions: `pgcrypto` (UUIDs), `vector` (pgvector, for Phase 2+ embeddings), `unaccent` (accent-tolerant FTS, Phase 2)
- **Docker Compose**: `db` service (`pgvector/pgvector:pg16`) + `api` service + `web` (nginx) + `ollama` (local LLM, 3.3 — no `depends_on` from `api`: the stack works without it)

### Database schema design

Key design decisions baked into the schema:

- **readers vs. users**: `readers` are library members (physical people); `users` are login accounts (staff + optional self-service readers). A `user` may optionally link to a `reader` via `reader_id`.
- **Minor age logic**: `readers.birth_date` is the source of truth. There is no `is_minor` column — age and minor status are computed in the application layer at loan time (age is time-dependent, cannot be a `GENERATED COLUMN`).
- **bibliographic_records vs. book_instances**: Title-level metadata lives in `bibliographic_records` (with `dublin_core JSONB` and `marc_source TEXT` for MARC21); physical copies are `book_instances` with individual `status` and `barcode`.
- **MARC21 import (1.8)**: `marc.py` maps a pymarc record → bib fields + Dublin Core, preserving the original in `marc_source`. Physical copies come from the local **949** item field (barcode in `$i`, branch code in `$b` — constants in `marc.py`). Import is atomic per record (single CTE inserts the bib record + all its instances); a bad record (no title, duplicate barcode) is skipped and reported, not fatal.
- **Full-text search (2.1)**: a `hungarian_unaccent` text-search configuration (a `COPY` of the built-in `hungarian` config with the `unaccent` dictionary prepended to the token mappings) makes search accent-insensitive *and* Hungarian-stemmed. `bibliographic_records.search_vector` is a **STORED generated** `tsvector` weighting title (`A`) > author (`B`) > description (`C`), indexed with GIN (`idx_biblio_search`). The generated column is legal because `to_tsvector(regconfig, …)` is `IMMUTABLE` even when the config uses `unaccent` (the bare `unaccent()` function is only `STABLE`, so it can't be used directly in a generated column / expression index). `GET /catalog/search` parses user input with `websearch_to_tsquery` and ranks with `ts_rank`.
- **Semantic embeddings (2.3)**: `bibliographic_records.embedding` is a pgvector `vector(384)` filled by a multilingual `sentence-transformers` model (`paraphrase-multilingual-MiniLM-L12-v2`, normalized). `embeddings.py` keeps the `sentence_transformers` import **lazy** (only on first model load) and exposes the model as a **singleton dependency** `get_embedder` so tests override it with a deterministic fake (no torch needed). Writing an embedding is **best-effort** (like audit): inference runs in a threadpool (`asyncio.to_thread`) and any failure is logged, never raised, so create/import never break — the record is just left embedding-less for the backfill to fill. Embeddings are generated on record create, on update when title/author/description change, and per imported MARC record; `POST /catalog/embeddings/backfill` (and `scripts/backfill_embeddings.py`) embed all `embedding IS NULL` rows. The vector similarity index is deferred to 2.4. **Heads-up:** adding `sentence-transformers` makes the API image large (pulls torch); the test suite never loads the real model (fake embedder), and the model itself downloads on first embedding call at runtime.
- **Faceted browse (2.2)**: `GET /catalog/browse` filters bib records by `author` / `publication_year` / `language` / `availability` (derived: a title is "available" iff it has an `available` copy) plus an optional FTS `q`, and returns the result page, a `total`, and facet buckets with counts. Each facet is computed **excluding its own dimension** (`_browse_conditions(..., exclude=…)`), so a selected value doesn't collapse that facet — the user still sees the other options. `q` is always applied (it's a search constraint, not a facet).
- **Semantic + hybrid search (2.4 / 2.5)**: the embedding column carries an HNSW cosine index (`idx_biblio_embedding`, `vector_cosine_ops`). `GET /catalog/search/semantic` embeds the query (via `get_embedder`, off the event loop), orders by cosine distance `<=>`, and returns a `score` = `1 - distance`. `GET /catalog/search/hybrid` fuses the FTS ranking and the semantic ranking with **Reciprocal Rank Fusion** (`sum(1/(k + rank))`, `k=60`) in a single CTE query — RRF needs no score normalization and reliably beats either list alone. Both compute the query vector through `_query_vector`, which returns **503** if the model is unavailable (semantic/hybrid can't be served meaningfully without it). The frontend Catalog view has a browse/semantic/hybrid mode selector.
- **Reader preference embeddings (3.1)**: `readers.preference_embedding vector(384)` + `preference_updated_at`. `preferences.py` aggregates the reader's history — record embeddings of borrowed (weight 1.0) and reserved (0.5, cancelled excluded) titles — into a **weighted mean with exponential recency decay** (half-life `PREFERENCE_HALF_LIFE_DAYS`, default 180 days), normalized to a unit vector so 3.2 can query nearest titles directly with pgvector cosine. The pure aggregation (`recency_weight`, `aggregate_preference`) is DB-free and unit-tested. Updates are **best-effort** (audit/embedding pattern): refreshed on loan create and reservation create, never failing the main operation; manual recompute via `POST /readers/{id}/preference/rebuild` (single) and `POST /readers/preferences/rebuild` (batch, e.g. after an embedding backfill), inspection via `GET /readers/{id}/preference`. No vector index on readers — the 3.2 recommender searches *books* by the reader's vector (that's `idx_biblio_embedding`), not readers by vector.
- **Content-based recommender (3.2)**: `GET /readers/{id}/recommendations` orders catalog records by cosine distance (`<=>`) between `bibliographic_records.embedding` and the reader's stored preference vector (both unit-normalized; `score = 1 - distance`, uses `idx_biblio_embedding`). "Known" titles are excluded in SQL with two `NOT EXISTS` subqueries: any loan by the reader (returned included — they already know it) and any active (`waiting`/`ready`) reservation; `available_only=true` additionally requires an `available` copy (reuses `_AVAILABLE_EXISTS`). A reader without a preference vector gets an empty list (not an error — nothing to recommend from yet). Permission `READER_READ`, like the preference endpoints.
- **Local LLM / Ollama (3.3)**: `llm.py` has no FastAPI/DB deps (like `security.py`) — `OllamaClient` (httpx, non-streaming `/api/generate`) raises typed `LLMTimeoutError` / `LLMUnavailableError`; the router translates them (504 / 503, never a bare 500). Generation is **deterministic** (`temperature=0` + fixed `seed`) so the same prompt yields the same answer (the 3.3 acceptance criterion). `build_prompt(question, context)` is the RAG-ready template (context block before the question); `SYSTEM_PROMPT` answers in the asker's language and refuses to invent answers beyond the given context. The client is a singleton dependency `get_llm` overridden in tests with a fake (no running Ollama needed). Ollama unavailability is an *expected state* — pulling the model is a manual one-time step (`docker compose exec ollama ollama pull llama3.2`); `GET /ai/health` reports it as `status: unavailable` with 200, and `model_available` accounts for Ollama's `name:tag` format. Env: `OLLAMA_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_SECONDS`.
- **RAG knowledge base (3.4)**: `knowledge_chunks` (source, title, chunk_index, content, `embedding vector(384)`, HNSW cosine index; `UNIQUE (source, chunk_index)`) holds policy/FAQ/opening-hours texts for the 3.5 chatbot. `knowledge.py`: `chunk_text` is a pure, deterministic paragraph-boundary chunker (groups paragraphs up to `KNOWLEDGE_CHUNK_CHARS`, default 1000; overlong paragraphs split at word boundaries); `ingest_document` is **per-source idempotent** (re-ingesting a `source` replaces its chunks) and — unlike record embeddings — **not** best-effort: a chunk without an embedding is invisible to search, so embedding failure raises `EmbeddingUnavailableError` (router → 503) and vectors are computed *before* the delete, so existing content survives a model outage; empty text doesn't delete either (422). Endpoints: ingest/list/delete under `USER_MANAGE` (system content, not catalog data), semantic `GET /knowledge/search` under `CATALOG_READ` returning source attribution (`source`, `title`, `chunk_index`, `score`). Sample sources in `db/knowledge/*.md` (their circulation facts match the real system rules — 28 days, 3 renewals, 50 Ft/day capped at 5000 — plus desk-level policy the ILS doesn't enforce, e.g. a 6-item limit); `scripts/load_knowledge.py` ingests them directly via the pool (no auth), title = first markdown heading.
- **RAG chatbot (3.5)**: `POST /ai/chat` (`CATALOG_READ`, no audit — high-volume reader traffic) glues 3.3 + 3.4: question → `_query_vector` → `search_chunks` top-`RAG_TOP_K` → `rag.relevant_chunks` filters by `RAG_MIN_SCORE` (default 0.35). Out-of-context handling is **two-layered**: below the threshold the LLM is *not called* — the fixed `NO_COVERAGE_ANSWER` returns with `grounded: false` (deterministic, cheap, not dependent on model behavior); with coverage, `RAG_SYSTEM_PROMPT` binds the model to the numbered context (`[1]`, `[2]` …) and to the same fixed refusal sentence. The response `sources` list (`ref`/`source`/`title`/`chunk_index`/`score`) follows the prompt's numbering, so `[n]` citations in the answer are resolvable. Error mapping as in 3.3: embedder failure → 503, LLM timeout → 504, Ollama unreachable → 503. Pure logic (`relevant_chunks`, `build_context`, `chunk_label`) lives in `rag.py`, testable without DB/LLM.
- **Web archive (4.1)**: `archive_targets` is the URL list (with `is_active` to pause a target without losing history); `archive_captures` is the append-only crawl log (`BIGINT IDENTITY`, like `audit_log`; survives target deletion via `ON DELETE SET NULL` + denormalized `url`). Content lives in standard WARC files, not the DB: each run of `archive.run_archive` opens a new timestamped `fluxlib-*.warc.gz` (warcinfo record + one `response` record per fetched URL) in `ARCHIVE_DIR` (the `archive_data` volume) — runs are point-in-time snapshots, old files are never touched. Fetching uses httpx (`follow_redirects`, record URI = final URL); transport headers (`content-encoding` etc.) are dropped from the WARC record because httpx returns the decoded body. Non-2xx responses are still archived (a 404 is a faithful capture — `http_status` tells the story); only network/protocol errors count as `failed`, and a failed URL never stops the run. Scheduled nightly like the fee job (`ARCHIVE_CRAWL_HOUR`, no-op on an empty target list) + manual `POST /archive/run`; everything under `/archive` requires `USER_MANAGE` (system infrastructure — the reader-facing side is 4.6). Tests inject `httpx.MockTransport` + `tmp_path`, so no network is needed.
- **Content extraction (4.2)**: a **separate pass over the WARCs**, not part of the fetch — the WARC stays the source of truth, so extraction can be re-run later (delete the rows) with a better extractor. `extract.run_extraction` selects successful captures with no `archive_documents` row, reads each WARC file once (matching records by `WARC-Record-ID`), decodes by the Content-Type charset, and runs `trafilatura` (in `asyncio.to_thread`, JSON output with metadata) → `archive_documents`: main text (nav/footer stripped) + `metadata JSONB` (author/date/language …; `text`/`raw_text`/`comments` excluded as redundant). Every processed capture gets a row with an outcome `status` — `extracted`, `empty` (no extractable text), `unsupported` (non-HTML) — so re-runs are idempotent and skip them; a **missing WARC file only logs** (no row), so restoring the volume lets those captures be retried. Chained after the nightly crawl (`main.nightly_web_archive`) + manual `POST /archive/extract/run`; browse via `GET /archive/documents` (summaries with `text_chars`, no body) and `/{id}` (full text + metadata). Heads-up: trafilatura needs `lxml_html_clean` (via justext) — pinned in requirements.
- **Reservations** are title-level (queue against `bibliographic_record_id`), not instance-level.
- **RBAC**: `roles` → `role_permissions` → `permissions`. Permissions are string codes (`CATALOG_READ`, `CATALOG_WRITE`, `READER_READ`, `READER_WRITE`, `LOAN_MANAGE`, `USER_MANAGE`). Three seeded roles: `admin` (all), `librarian` (catalog + readers + loans), `reader` (read-only self-service).
- **audit_log** uses `BIGINT GENERATED ALWAYS AS IDENTITY` (not UUID) for append-only high-volume logging. Writes go through `audit.record_audit` (1.10), which is **best-effort**: an audit-insert failure is logged, not raised, so it never breaks the underlying operation. Endpoints that audit take the user via `user: dict = Depends(require_permission(...))` (declared **before** `pool` so auth resolves first — keeping the 401/403-without-DB test contract).

### Planned phases

See `Konyvtari_rendszer_feladatlista.md` for full dependency-ordered task list:
- Phase 1 (done): Core ILS (auth/RBAC, reader CRUD, catalog, loans, overdue fees, MARC21 import, frontend, audit+tests)
- Phase 2 (done): Search (FTS with Hungarian/unaccent, faceted browse, pgvector embeddings, semantic + hybrid ranking)
- Phase 3 (done): AI services (reader preference embeddings, recommendations, local LLM via Ollama, RAG knowledge base + chatbot, frontend for both)
- Phase 4 (in progress): Digital archive — 4.1 webcrawl/WARC + 4.2 content extraction done; next: OCR (4.3), NLP (4.4), metadata indexing (4.5), special collections search (4.6)
