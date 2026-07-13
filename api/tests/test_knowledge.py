"""RAG tudásbázis (3.4) tesztjei — valódi modell nélkül.

A darabolás tiszta függvényként fut; az ingest/keresés a ``FakePool`` +
``FakeEmbedder`` párossal. Itt a *szerződést* ellenőrizzük: bekezdés-határos
darabolás, idempotens csere (törlés + beszúrás), forrásmegjelöléses találat,
és hogy modell-hibánál a meglévő tartalom érintetlen marad (503).
"""

from deps import get_current_user
from embeddings import get_embedder
from knowledge import chunk_text

CHUNK_ID = "55555555-5555-5555-5555-555555555555"


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


class BrokenEmbedder:
    """Modell-hibát szimuláló embedder (pl. nem tölthető be a modell)."""

    def embed(self, text: str) -> list[float]:
        raise RuntimeError("a modell nem elérhető")


# --- chunk_text (tiszta függvény) -----------------------------------------

def test_chunk_text_empty_is_empty():
    assert chunk_text("") == []
    assert chunk_text("   \n\n  ") == []


def test_chunk_text_short_text_single_chunk():
    assert chunk_text("Egyetlen rövid bekezdés.") == ["Egyetlen rövid bekezdés."]


def test_chunk_text_groups_paragraphs_up_to_limit():
    text = "Első bekezdés.\n\nMásodik bekezdés.\n\nHarmadik bekezdés."
    # Bőven belefér egy darabba: együtt maradnak, bekezdés-határral.
    assert chunk_text(text, max_chars=100) == [
        "Első bekezdés.\n\nMásodik bekezdés.\n\nHarmadik bekezdés."
    ]


def test_chunk_text_splits_at_paragraph_boundary():
    text = "A" * 60 + "\n\n" + "B" * 60
    chunks = chunk_text(text, max_chars=100)
    assert chunks == ["A" * 60, "B" * 60]


def test_chunk_text_hard_splits_long_paragraph_at_word_boundary():
    text = "szó " * 50  # ~200 karakter, egyetlen bekezdés
    chunks = chunk_text(text, max_chars=80)
    assert len(chunks) > 1
    assert all(len(c) <= 80 for c in chunks)
    # Szóhatáron vág: nem törik ketté szó.
    assert all(not c.startswith("zó") for c in chunks)


def test_chunk_text_deterministic():
    text = "Első.\n\n" + "Hosszú bekezdés. " * 30
    assert chunk_text(text, max_chars=120) == chunk_text(text, max_chars=120)


# --- POST /knowledge/documents ---------------------------------------------

def test_ingest_unauthenticated_401(client):
    resp = client.post(
        "/knowledge/documents", json={"source": "gyik.md", "text": "Szöveg."}
    )
    assert resp.status_code == 401


def test_ingest_forbidden_without_user_manage(app, client):
    _override_user(app, {"CATALOG_WRITE"})
    resp = client.post(
        "/knowledge/documents", json={"source": "gyik.md", "text": "Szöveg."}
    )
    assert resp.status_code == 403


def test_ingest_replaces_source_chunks(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    deleted = []
    inserted = []

    def handler(query, args):
        if "DELETE FROM knowledge_chunks" in query:
            deleted.append(args[0])
        if "INSERT INTO knowledge_chunks" in query:
            inserted.append(args)
        return None

    use_pool(handler)
    resp = client.post(
        "/knowledge/documents",
        json={
            "source": "gyik.md",
            "title": "GYIK",
            "text": "Első bekezdés.\n\nMásodik bekezdés.",
        },
    )
    assert resp.status_code == 201
    assert resp.json() == {"source": "gyik.md", "chunks": 1}
    # Idempotens csere: előbb a forrás régi darabjai törlődnek.
    assert deleted == ["gyik.md"]
    # A beszúrt darab: forrás, cím, sorszám, tartalom, pgvector-literál.
    source, title, index, content, vector = inserted[0]
    assert (source, title, index) == ("gyik.md", "GYIK", 0)
    assert "Első bekezdés." in content
    assert vector.startswith("[") and vector.endswith("]")


def test_ingest_empty_text_422_without_delete(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    queries = []

    def handler(query, args):
        queries.append(query)
        return None

    use_pool(handler)
    resp = client.post(
        "/knowledge/documents", json={"source": "ures.md", "text": "   \n\n  "}
    )
    assert resp.status_code == 422
    # Üres dokumentum nem törli a forrás meglévő darabjait.
    assert not any("DELETE" in q for q in queries)


def test_ingest_model_failure_503_keeps_existing(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    app.dependency_overrides[get_embedder] = lambda: BrokenEmbedder()
    queries = []

    def handler(query, args):
        queries.append(query)
        return None

    use_pool(handler)
    resp = client.post(
        "/knowledge/documents", json={"source": "gyik.md", "text": "Szöveg."}
    )
    assert resp.status_code == 503
    # A vektorok a törlés előtt készülnek: hibánál semmi sem törlődött.
    assert not any("DELETE" in q for q in queries)


# --- GET /knowledge/search ---------------------------------------------------

def test_search_unauthenticated_401(client):
    resp = client.get("/knowledge/search", params={"q": "nyitvatartás"})
    assert resp.status_code == 401


def test_search_returns_results_with_source(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})

    def handler(query, args):
        if "FROM knowledge_chunks" in query:
            return [
                {
                    "id": CHUNK_ID,
                    "source": "nyitvatartas.md",
                    "title": "Nyitvatartás",
                    "chunk_index": 0,
                    "content": "Szerda: 10:00–20:00",
                    "score": 0.88,
                }
            ]
        return None

    use_pool(handler)
    resp = client.get("/knowledge/search", params={"q": "mikor van nyitva szerdán"})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    # Forrásmegjelölés: honnan való a találat.
    assert body[0]["source"] == "nyitvatartas.md"
    assert body[0]["title"] == "Nyitvatartás"
    assert body[0]["chunk_index"] == 0
    assert body[0]["score"] == 0.88


def test_search_model_failure_503(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    app.dependency_overrides[get_embedder] = lambda: BrokenEmbedder()
    use_pool(lambda query, args: None)
    resp = client.get("/knowledge/search", params={"q": "kérdés"})
    assert resp.status_code == 503


# --- Dokumentum-kezelés (lista + törlés) ------------------------------------

def test_list_documents_requires_user_manage(app, client):
    _override_user(app, {"CATALOG_READ"})
    resp = client.get("/knowledge/documents")
    assert resp.status_code == 403


def test_list_documents_with_counts(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})

    def handler(query, args):
        if "GROUP BY source" in query:
            return [
                {"source": "gyik.md", "title": "GYIK", "chunks": 6},
                {"source": "nyitvatartas.md", "title": None, "chunks": 2},
            ]
        return None

    use_pool(handler)
    resp = client.get("/knowledge/documents")
    assert resp.status_code == 200
    assert resp.json() == [
        {"source": "gyik.md", "title": "GYIK", "chunks": 6},
        {"source": "nyitvatartas.md", "title": None, "chunks": 2},
    ]


def test_delete_document_removes_chunks(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})

    def handler(query, args):
        if "DELETE FROM knowledge_chunks" in query:
            return 3  # ennyi darab törlődött
        return None

    use_pool(handler)
    resp = client.delete("/knowledge/documents/gyik.md")
    assert resp.status_code == 204


def test_delete_missing_document_404(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})

    def handler(query, args):
        if "DELETE FROM knowledge_chunks" in query:
            return 0
        return None

    use_pool(handler)
    resp = client.delete("/knowledge/documents/nincs.md")
    assert resp.status_code == 404
