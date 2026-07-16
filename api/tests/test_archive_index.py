"""Metaadat + indexelés (4.5) tesztjei — valódi modell nélkül.

A Dublin Core leképezés tiszta függvény; az indexelés a ``FakePool`` +
``FakeEmbedder`` (conftest) párossal fut. A szerződés: az AI-metaadat DCMI-
elemekké képződik le (a MARC-import formátumával megegyezően: listák, üresek
kimaradnak), az embedding a 2.3-as pipeline-nal készül, és az archivált
tartalmak ugyanúgy kereshetők, mint a katalógus (FTS rangsorral + szemantikus
score-ral); a modell hiánya 503, a már indexelt sorok érintetlenek.
"""

import asyncio
import json

from archive_index import embedding_text, run_indexing, to_dublin_core
from conftest import FakeEmbedder
from deps import get_current_user
from embeddings import get_embedder
from knowledge import EmbeddingUnavailableError

DOC_ID = "66666666-6666-6666-6666-666666666666"


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


class BrokenEmbedder:
    def embed(self, text):
        raise RuntimeError("a modell nem elérhető")


# --- to_dublin_core (tiszta függvény) ----------------------------------------

def test_dublin_core_full_mapping():
    dc = to_dublin_core(
        url="https://example.hu/proba",
        title="Próba cikk",
        metadata={
            "author": "Kovács Anna",
            "date": "2026-07-01",
            "language": "hu",
            "sitename": "Példa Hírek",
            "excerpt": "Rövid kivonat.",
            "hostname": "example.hu",
        },
        keywords=[{"keyword": "árvíztűrő", "score": 0.9}],
        entities=[
            {"text": "Budapest", "label": "LOC"},
            {"text": "Kovács Anna", "label": "PER"},
        ],
        topic={"id": 0, "label": "könyvtár / archívum", "words": ["könyvtár", "archívum"]},
    )
    assert dc["title"] == ["Próba cikk"]
    assert dc["creator"] == ["Kovács Anna"]
    assert dc["date"] == ["2026-07-01"]
    assert dc["language"] == ["hu"]
    assert dc["publisher"] == ["Példa Hírek"]
    assert dc["identifier"] == ["https://example.hu/proba"]
    assert dc["type"] == ["Text"]
    # Tárgyszavak: kulcsszavak + a téma szavai, ismétlés nélkül.
    assert dc["subject"] == ["árvíztűrő", "könyvtár", "archívum"]
    # Térbeli lefedettség: csak a hely-típusú entitás.
    assert dc["coverage"] == ["Budapest"]


def test_dublin_core_omits_empty_elements():
    dc = to_dublin_core(
        url="https://example.hu/", title=None, metadata=None,
        keywords=None, entities=None, topic=None,
    )
    assert dc == {"identifier": ["https://example.hu/"], "type": ["Text"]}
    assert "title" not in dc and "subject" not in dc


def test_embedding_text_combines_meaningful_parts():
    text = embedding_text(
        "Próba cikk",
        [{"keyword": "árvíztűrő", "score": 0.9}, {"keyword": "könyvtár", "score": 0.8}],
        "A dokumentum hosszú szövege. " * 100,
    )
    assert text.startswith("Próba cikk\nárvíztűrő, könyvtár\n")
    # A szövegtörzs korlátozott: a modellnek a szövegkezdet megy.
    assert len(text) < 1200


# --- run_indexing --------------------------------------------------------------

PENDING_ROW = {
    "id": "doc-1",
    "url": "https://example.hu/proba",
    "title": "Próba cikk",
    "text": "A cikk szövege.",
    "metadata": json.dumps({"author": "Kovács Anna"}),
    "keywords": json.dumps([{"keyword": "árvíztűrő", "score": 0.9}]),
    "entities": None,
    "topic": None,
}


def _index_pool(pending, updates):
    from conftest import FakePool

    def handler(query, args):
        if "FROM archive_documents" in query:
            return pending
        if "UPDATE archive_documents" in query:
            updates.append(args)
        return None

    return FakePool(handler)


def test_run_indexing_writes_dublin_core_and_embedding():
    updates = []
    summary = asyncio.run(
        run_indexing(_index_pool([PENDING_ROW], updates), FakeEmbedder())
    )
    assert summary == {"indexed": 1}
    doc_id, dc_json, vector = updates[0]
    assert doc_id == "doc-1"
    dc = json.loads(dc_json)
    assert dc["title"] == ["Próba cikk"]
    assert dc["creator"] == ["Kovács Anna"]
    assert dc["subject"] == ["árvíztűrő"]
    # pgvector-literál a 2.3-as pipeline-ból.
    assert vector.startswith("[") and vector.endswith("]")


def test_run_indexing_nothing_pending():
    updates = []
    summary = asyncio.run(run_indexing(_index_pool([], updates), FakeEmbedder()))
    assert summary == {"indexed": 0}
    assert updates == []


def test_run_indexing_model_failure_aborts():
    updates = []
    try:
        asyncio.run(
            run_indexing(_index_pool([PENDING_ROW], updates), BrokenEmbedder())
        )
        raised = False
    except EmbeddingUnavailableError:
        raised = True
    assert raised
    assert updates == []


# --- POST /archive/index/run ----------------------------------------------------

def test_index_run_unauthenticated_401(client):
    resp = client.post("/archive/index/run")
    assert resp.status_code == 401


def test_index_run_forbidden_without_user_manage(app, client):
    _override_user(app, {"CATALOG_READ"})
    resp = client.post("/archive/index/run")
    assert resp.status_code == 403


def test_index_run_empty_and_audited(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    audits = []

    def handler(query, args):
        if "FROM archive_documents" in query:
            return []
        if "INSERT INTO audit_log" in query:
            audits.append(args)
        return None

    use_pool(handler)
    resp = client.post("/archive/index/run")
    assert resp.status_code == 200
    assert resp.json() == {"indexed": 0}
    assert audits[0][1] == "ARCHIVE_INDEX_RUN"


def test_index_run_model_failure_503(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    app.dependency_overrides[get_embedder] = lambda: BrokenEmbedder()
    use_pool(lambda q, a: [PENDING_ROW] if "FROM archive_documents" in q else None)
    resp = client.post("/archive/index/run")
    assert resp.status_code == 503


# --- GET /archive/search (+ /semantic) --------------------------------------------

def test_archive_search_unauthenticated_401(client):
    resp = client.get("/archive/search", params={"q": "árvíztűrő"})
    assert resp.status_code == 401


def test_archive_search_ranked_results(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})

    def handler(query, args):
        if "websearch_to_tsquery" in query:
            assert args[0] == "árvíztűrő"
            return [
                {
                    "id": DOC_ID,
                    "url": "https://example.hu/proba",
                    "title": "Próba cikk",
                    "status": "extracted",
                    "rank": 0.61,
                    "extracted_at": "2026-07-16 03:05:00+00",
                }
            ]
        return None

    use_pool(handler)
    resp = client.get("/archive/search", params={"q": "árvíztűrő"})
    assert resp.status_code == 200
    body = resp.json()
    assert body[0]["title"] == "Próba cikk"
    assert body[0]["rank"] == 0.61


def test_archive_semantic_search_scored_results(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})

    def handler(query, args):
        if "embedding <=>" in query:
            # A lekérdezés-vektor pgvector-literálként érkezik.
            assert args[0].startswith("[")
            return [
                {
                    "id": DOC_ID,
                    "url": "https://example.hu/proba",
                    "title": "Próba cikk",
                    "status": "ocr",
                    "score": 0.83,
                    "extracted_at": "2026-07-16 03:05:00+00",
                }
            ]
        return None

    use_pool(handler)
    resp = client.get("/archive/search/semantic", params={"q": "régi árvizek"})
    assert resp.status_code == 200
    assert resp.json()[0]["score"] == 0.83


def test_archive_semantic_search_model_failure_503(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    app.dependency_overrides[get_embedder] = lambda: BrokenEmbedder()
    use_pool(lambda q, a: None)
    resp = client.get("/archive/search/semantic", params={"q": "kérdés"})
    assert resp.status_code == 503
