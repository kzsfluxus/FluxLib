"""Szemantikus embedding (2.3) tesztjei — valódi modell nélkül.

A modellt a ``conftest.FakeEmbedder`` helyettesíti (``get_embedder`` override),
így itt a *logikát* ellenőrizzük: a bemenet összeállítását, a pgvector-literált,
a rekord-létrehozáskori embedding-írást és a backfill-végpontot.
"""

from embeddings import EMBEDDING_DIM, record_text, to_vector_literal
from deps import get_current_user

REC_ID = "33333333-3333-3333-3333-333333333333"


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


def _rec_row(**over):
    row = {
        "id": REC_ID,
        "title": "A Pál utcai fiúk",
        "author": "Molnár Ferenc",
        "publisher": "Móra",
        "publication_year": 1907,
        "isbn": "9789631181234",
        "language": "hu",
        "description": None,
        "dublin_core": None,
        "marc_source": None,
        "created_at": "2026-06-24T10:00:00+00:00",
        "updated_at": "2026-06-24T10:00:00+00:00",
    }
    row.update(over)
    return row


# --- Tiszta segédfüggvények ---------------------------------------------

def test_record_text_joins_present_fields():
    assert record_text("Cím", "Szerző", "Leírás") == "Cím\nSzerző\nLeírás"


def test_record_text_skips_none():
    assert record_text("Cím", None, None) == "Cím"
    assert record_text("Cím", None, "Leírás") == "Cím\nLeírás"


def test_to_vector_literal_format():
    assert to_vector_literal([0.0, 1.0, -0.5]) == "[0,1,-0.5]"
    assert to_vector_literal([0.1] * EMBEDDING_DIM).count(",") == EMBEDDING_DIM - 1


# --- Embedding rekord-létrehozáskor -------------------------------------

def test_create_record_writes_embedding(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})
    captured = {}

    def handler(query, args):
        if "INSERT INTO bibliographic_records" in query:
            return _rec_row()
        if "UPDATE bibliographic_records SET embedding" in query:
            captured["vector"] = args[0]
            captured["record_id"] = args[1]
            return None
        return None

    use_pool(handler)
    resp = client.post("/catalog/records", json={"title": "A Pál utcai fiúk"})
    assert resp.status_code == 201
    # A fake embedder 384 hosszú vektort ad → pgvector-literál került az UPDATE-be.
    assert captured["vector"].startswith("[") and captured["vector"].endswith("]")
    assert captured["record_id"] == REC_ID


# --- Backfill-végpont ----------------------------------------------------

def test_backfill_unauthenticated_401(client):
    resp = client.post("/catalog/embeddings/backfill")
    assert resp.status_code == 401


def test_backfill_forbidden_without_write(app, client):
    _override_user(app, {"CATALOG_READ"})
    resp = client.post("/catalog/embeddings/backfill")
    assert resp.status_code == 403


def test_backfill_embeds_missing(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        if "WHERE embedding IS NULL" in query:
            return [
                {"id": "r1", "title": "Első", "author": None, "description": None},
                {"id": "r2", "title": "Második", "author": "Sz", "description": "D"},
            ]
        return None  # UPDATE-ek

    use_pool(handler)
    resp = client.post("/catalog/embeddings/backfill")
    assert resp.status_code == 200
    assert resp.json() == {"processed": 2, "embedded": 2, "failed": 0}
