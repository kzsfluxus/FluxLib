"""Tartalom-alapú ajánló (3.2) tesztjei.

A ``FakePool`` szimulálja az olvasót és a katalógust; itt a *szerződést*
ellenőrizzük: a preferencia-vektor kerül a hasonlósági lekérdezésbe, a már
ismert címek kizárása benne van a SQL-ben, és vektor híján üres az ajánlás.
"""

from deps import get_current_user

READER_ID = "44444444-4444-4444-4444-444444444444"
PREF_VECTOR = "[0.6,0.8]"


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


def _reader_row(embedding=PREF_VECTOR):
    return {"id": READER_ID, "embedding": embedding}


def _rec_row(rec_id, title, score):
    return {
        "id": rec_id,
        "title": title,
        "author": "Szerző",
        "publisher": None,
        "publication_year": 2020,
        "isbn": None,
        "language": "hu",
        "description": None,
        "dublin_core": None,
        "marc_source": None,
        "created_at": "2026-07-13T12:00:00+00:00",
        "updated_at": "2026-07-13T12:00:00+00:00",
        "score": score,
    }


# --- Jogosultság ----------------------------------------------------------

def test_recommendations_unauthenticated_401(client):
    resp = client.get(f"/readers/{READER_ID}/recommendations")
    assert resp.status_code == 401


def test_recommendations_forbidden_without_read(app, client):
    _override_user(app, {"CATALOG_READ"})
    resp = client.get(f"/readers/{READER_ID}/recommendations")
    assert resp.status_code == 403


# --- Alapesetek -----------------------------------------------------------

def test_recommendations_reader_not_found(app, client, use_pool):
    _override_user(app, {"READER_READ"})
    use_pool(lambda query, args: None)
    resp = client.get(f"/readers/{READER_ID}/recommendations")
    assert resp.status_code == 404


def test_recommendations_without_preference_is_empty(app, client, use_pool):
    _override_user(app, {"READER_READ"})

    def handler(query, args):
        if "FROM readers" in query:
            return _reader_row(embedding=None)
        raise AssertionError(f"Váratlan lekérdezés: {query}")

    use_pool(handler)
    resp = client.get(f"/readers/{READER_ID}/recommendations")
    assert resp.status_code == 200
    assert resp.json() == []


def test_recommendations_ranked_by_score(app, client, use_pool):
    _override_user(app, {"READER_READ"})
    captured = {}

    def handler(query, args):
        if "FROM readers" in query:
            return _reader_row()
        if "ORDER BY br.embedding" in query:
            captured["query"] = query
            captured["args"] = args
            return [
                _rec_row("r1", "Legjobb találat", 0.92),
                _rec_row("r2", "Második", 0.85),
            ]
        return None

    use_pool(handler)
    resp = client.get(f"/readers/{READER_ID}/recommendations")
    assert resp.status_code == 200
    body = resp.json()
    assert [r["title"] for r in body] == ["Legjobb találat", "Második"]
    assert body[0]["score"] == 0.92

    # A tárolt preferencia-vektor megy a hasonlósági lekérdezésbe.
    assert captured["args"][1] == PREF_VECTOR
    # Az ismert címek kizárása a lekérdezés része: kölcsönzések + aktív előjegyzések.
    assert captured["query"].count("NOT EXISTS") == 2
    assert "FROM loans l" in captured["query"]
    assert "FROM reservations res" in captured["query"]
    # Az aktív előjegyzés-állapotok paraméterként mennek.
    assert captured["args"][3] == ["waiting", "ready"]


def test_recommendations_available_only_filters(app, client, use_pool):
    _override_user(app, {"READER_READ"})
    captured = {}

    def handler(query, args):
        if "FROM readers" in query:
            return _reader_row()
        if "ORDER BY br.embedding" in query:
            captured["query"] = query
            return []
        return None

    use_pool(handler)
    resp = client.get(
        f"/readers/{READER_ID}/recommendations", params={"available_only": "true"}
    )
    assert resp.status_code == 200
    assert "bi.status = 'available'" in captured["query"]


def test_recommendations_limit_passed(app, client, use_pool):
    _override_user(app, {"READER_READ"})
    captured = {}

    def handler(query, args):
        if "FROM readers" in query:
            return _reader_row()
        if "ORDER BY br.embedding" in query:
            captured["args"] = args
            return []
        return None

    use_pool(handler)
    resp = client.get(f"/readers/{READER_ID}/recommendations", params={"limit": 5})
    assert resp.status_code == 200
    assert captured["args"][2] == 5
