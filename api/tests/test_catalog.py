"""Katalógus (1.5) tesztjei — DB nélkül.

A végpontok a ``FakePool`` + ``get_current_user`` override párossal futnak; a
handler a query szövege alapján dönt, mit ad vissza. A vonalkód-ütközés és a
hibás telephely DB-hibáit a handler ``asyncpg`` kivétel dobásával szimulálja.
"""

import asyncpg

from deps import get_current_user

REC_ID = "33333333-3333-3333-3333-333333333333"
INST_ID = "44444444-4444-4444-4444-444444444444"
BRANCH_ID = "55555555-5555-5555-5555-555555555555"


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


def _inst_row(**over):
    row = {
        "id": INST_ID,
        "bibliographic_record_id": REC_ID,
        "barcode": "BC-001",
        "branch_id": None,
        "status": "available",
        "condition": "good",
        "acquired_at": None,
    }
    row.update(over)
    return row


# --- Jogosultságok -------------------------------------------------------

def test_create_record_unauthenticated_401(client):
    resp = client.post("/catalog/records", json={"title": "X"})
    assert resp.status_code == 401


def test_create_record_forbidden_without_write(app, client):
    _override_user(app, {"CATALOG_READ"})
    resp = client.post("/catalog/records", json={"title": "X"})
    assert resp.status_code == 403


# --- Bibliográfiai rekord CRUD ------------------------------------------

def test_create_record_with_dublin_core(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})
    dc = {"creator": "Molnár Ferenc", "language": "hu"}
    use_pool(lambda q, a: _rec_row(dublin_core=dc))
    resp = client.post(
        "/catalog/records",
        json={"title": "A Pál utcai fiúk", "dublin_core": dc},
    )
    assert resp.status_code == 201
    assert resp.json()["dublin_core"] == dc


def test_get_record_with_instances(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})

    def handler(query, args):
        if "FROM book_instances" in query:
            return [_inst_row(), _inst_row(id="x", barcode="BC-002")]
        return _rec_row()

    use_pool(handler)
    resp = client.get(f"/catalog/records/{REC_ID}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == REC_ID
    assert len(body["instances"]) == 2


def test_get_record_not_found_404(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    use_pool(lambda q, a: None)
    resp = client.get(f"/catalog/records/{REC_ID}")
    assert resp.status_code == 404


def test_list_records(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    use_pool(lambda q, a: [_rec_row(), _rec_row(id="x")])
    resp = client.get("/catalog/records")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


def test_update_record(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})
    use_pool(lambda q, a: _rec_row(publisher="Új Kiadó"))
    resp = client.patch(
        f"/catalog/records/{REC_ID}", json={"publisher": "Új Kiadó"}
    )
    assert resp.status_code == 200
    assert resp.json()["publisher"] == "Új Kiadó"


def test_delete_record_with_instances_409(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        if "count(*)" in query:
            return 2  # van példány → nem törölhető
        return None

    use_pool(handler)
    resp = client.delete(f"/catalog/records/{REC_ID}")
    assert resp.status_code == 409


def test_delete_record_succeeds_204(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        if "count(*)" in query:
            return 0
        if "DELETE FROM bibliographic_records" in query:
            return {"id": REC_ID}
        return None

    use_pool(handler)
    resp = client.delete(f"/catalog/records/{REC_ID}")
    assert resp.status_code == 204


def test_delete_record_not_found_404(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        if "count(*)" in query:
            return 0
        return None  # DELETE RETURNING → nincs ilyen

    use_pool(handler)
    resp = client.delete(f"/catalog/records/{REC_ID}")
    assert resp.status_code == 404


# --- Teljes szöveges keresés (2.1) --------------------------------------

def test_search_unauthenticated_401(client):
    resp = client.get("/catalog/search?q=alma")
    assert resp.status_code == 401


def test_search_requires_query_param_422(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    use_pool(lambda q, a: [])  # nem hívódik meg: a q validáció előbb elveti
    resp = client.get("/catalog/search")  # nincs q → validációs hiba
    assert resp.status_code == 422


def test_search_returns_ranked_results(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})

    def handler(query, args):
        assert "websearch_to_tsquery" in query
        assert "ts_rank" in query
        return [
            _rec_row(rank=0.9),
            _rec_row(id="x", title="Más cím", rank=0.3),
        ]

    use_pool(handler)
    resp = client.get("/catalog/search?q=pál utcai")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 2
    assert body[0]["rank"] == 0.9
    assert body[0]["rank"] >= body[1]["rank"]


def test_search_no_matches_empty_list(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    use_pool(lambda q, a: [])
    resp = client.get("/catalog/search?q=nincsilyen")
    assert resp.status_code == 200
    assert resp.json() == []


def test_search_blank_query_short_circuits(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})

    def handler(query, args):
        raise AssertionError("blank query should not hit the database")

    use_pool(handler)
    resp = client.get("/catalog/search?q=%20%20")  # csak szóköz
    assert resp.status_code == 200
    assert resp.json() == []


# --- Szemantikus keresés (2.4) ------------------------------------------

def test_semantic_unauthenticated_401(client):
    resp = client.get("/catalog/search/semantic?q=barátság")
    assert resp.status_code == 401


def test_semantic_returns_ranked_results(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})

    def handler(query, args):
        assert "embedding <=> $1::vector" in query
        return [_rec_row(score=0.95), _rec_row(id="x", title="Más", score=0.71)]

    use_pool(handler)
    resp = client.get("/catalog/search/semantic?q=gyerekek háborúja")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 2
    assert body[0]["score"] == 0.95
    assert body[0]["score"] >= body[1]["score"]


def test_semantic_blank_query_short_circuits(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})

    def handler(query, args):
        raise AssertionError("blank query should not hit the database")

    use_pool(handler)
    resp = client.get("/catalog/search/semantic?q=%20%20")
    assert resp.status_code == 200
    assert resp.json() == []


# --- Hibrid keresés (2.5) ------------------------------------------------

def test_hybrid_unauthenticated_401(client):
    resp = client.get("/catalog/search/hybrid?q=barátság")
    assert resp.status_code == 401


def test_hybrid_returns_fused_results(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})

    def handler(query, args):
        assert "UNION ALL" in query  # RRF-fúzió a két rangsorból
        return [_rec_row(score=0.0325), _rec_row(id="x", title="Más", score=0.0164)]

    use_pool(handler)
    resp = client.get("/catalog/search/hybrid?q=pál utcai")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 2
    assert body[0]["score"] >= body[1]["score"]


# --- Fazettás böngészés (2.2) -------------------------------------------

def _browse_handler(**counts):
    """FakePool-handler a böngészéshez: a query szövege alapján ad vissza
    összesen / találat / fazetta sorokat."""

    def handler(query, args):
        if "count(*) AS total" in query:
            return 2
        if "ORDER BY title" in query:
            return [_rec_row(), _rec_row(id="x", title="Más", author="Más Szerző")]
        if "GROUP BY br.author" in query:
            return [{"value": "Molnár Ferenc", "count": 1},
                    {"value": "Más Szerző", "count": 1}]
        if "GROUP BY br.publication_year" in query:
            return [{"value": 1907, "count": 1}]
        if "GROUP BY br.language" in query:
            return [{"value": "hu", "count": 2}]
        if "GROUP BY 1" in query:  # elérhetőség-fazetta
            return [{"value": "available", "count": 1},
                    {"value": "unavailable", "count": 1}]
        return None

    return handler


def test_browse_unauthenticated_401(client):
    resp = client.get("/catalog/browse")
    assert resp.status_code == 401


def test_browse_forbidden_without_read(app, client):
    _override_user(app, set())  # nincs CATALOG_READ
    resp = client.get("/catalog/browse")
    assert resp.status_code == 403


def test_browse_returns_results_and_facets(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    use_pool(_browse_handler())
    resp = client.get("/catalog/browse")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    assert len(body["results"]) == 2
    facets = body["facets"]
    assert {b["value"]: b["count"] for b in facets["author"]} == {
        "Molnár Ferenc": 1, "Más Szerző": 1,
    }
    assert facets["publication_year"][0]["value"] == "1907"  # év szövegként
    assert {b["value"] for b in facets["availability"]} == {"available", "unavailable"}


def test_browse_invalid_availability_422(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    use_pool(_browse_handler())
    resp = client.get("/catalog/browse?availability=talan")
    assert resp.status_code == 422  # pattern elveti


def test_browse_author_filter_excluded_from_own_facet(app, client, use_pool):
    """Szerző-szűrésnél a szerző-fazetta NEM tartalmazza a szűrőfeltételt
    (a saját dimenziót kihagyjuk), a találatok viszont igen."""
    _override_user(app, {"CATALOG_READ"})
    seen = {}

    def handler(query, args):
        if "count(*) AS total" in query:
            seen["total_has_author"] = "br.author =" in query
            return 1
        if "ORDER BY title" in query:
            seen["results_has_author"] = "br.author =" in query
            return [_rec_row()]
        if "GROUP BY br.author" in query:
            seen["author_facet_has_author"] = "br.author =" in query
            return [{"value": "Molnár Ferenc", "count": 1}]
        if "GROUP BY br.publication_year" in query:
            seen["year_facet_has_author"] = "br.author =" in query
            return [{"value": 1907, "count": 1}]
        if "GROUP BY br.language" in query:
            return [{"value": "hu", "count": 1}]
        if "GROUP BY 1" in query:
            return [{"value": "available", "count": 1}]
        return None

    use_pool(handler)
    resp = client.get("/catalog/browse?author=Moln%C3%A1r%20Ferenc")
    assert resp.status_code == 200
    assert seen["results_has_author"] is True
    assert seen["total_has_author"] is True
    assert seen["author_facet_has_author"] is False   # saját dimenzió kihagyva
    assert seen["year_facet_has_author"] is True       # más fazetta megtartja


# --- Könyvpéldányok ------------------------------------------------------

def test_create_instance_succeeds(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        if "SELECT id FROM bibliographic_records" in query:
            return {"id": REC_ID}
        if "INSERT INTO book_instances" in query:
            return _inst_row(barcode="BC-001")
        return None

    use_pool(handler)
    resp = client.post(
        f"/catalog/records/{REC_ID}/instances",
        json={"barcode": "BC-001", "status": "available", "condition": "good"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["barcode"] == "BC-001"
    assert body["status"] == "available"


def test_create_instance_unknown_record_404(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})
    use_pool(lambda q, a: None)  # nincs ilyen rekord
    resp = client.post(
        f"/catalog/records/{REC_ID}/instances", json={"barcode": "BC-001"}
    )
    assert resp.status_code == 404


def test_create_instance_duplicate_barcode_409(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        if "SELECT id FROM bibliographic_records" in query:
            return {"id": REC_ID}
        if "INSERT INTO book_instances" in query:
            raise asyncpg.UniqueViolationError("duplicate barcode")
        return None

    use_pool(handler)
    resp = client.post(
        f"/catalog/records/{REC_ID}/instances", json={"barcode": "BC-001"}
    )
    assert resp.status_code == 409


def test_create_instance_bad_branch_422(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        if "SELECT id FROM bibliographic_records" in query:
            return {"id": REC_ID}
        if "INSERT INTO book_instances" in query:
            raise asyncpg.ForeignKeyViolationError("bad branch")
        return None

    use_pool(handler)
    resp = client.post(
        f"/catalog/records/{REC_ID}/instances",
        json={"barcode": "BC-001", "branch_id": BRANCH_ID},
    )
    assert resp.status_code == 422


def test_create_instance_invalid_status_422(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})
    use_pool(lambda q, a: {"id": REC_ID})
    resp = client.post(
        f"/catalog/records/{REC_ID}/instances",
        json={"barcode": "BC-001", "status": "nem_letezo"},
    )
    assert resp.status_code == 422  # Pydantic pattern elveti


def test_list_instances(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    use_pool(lambda q, a: [_inst_row(), _inst_row(id="x", barcode="BC-002")])
    resp = client.get(f"/catalog/records/{REC_ID}/instances")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


def test_get_instance_found(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    use_pool(lambda q, a: _inst_row())
    resp = client.get(f"/catalog/instances/{INST_ID}")
    assert resp.status_code == 200
    assert resp.json()["id"] == INST_ID


def test_get_instance_not_found_404(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    use_pool(lambda q, a: None)
    resp = client.get(f"/catalog/instances/{INST_ID}")
    assert resp.status_code == 404


def test_update_instance_status(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})
    use_pool(lambda q, a: _inst_row(status="lost"))
    resp = client.patch(
        f"/catalog/instances/{INST_ID}", json={"status": "lost"}
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "lost"


def test_update_instance_not_found_404(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})
    use_pool(lambda q, a: None)
    resp = client.patch(f"/catalog/instances/{INST_ID}", json={"status": "lost"})
    assert resp.status_code == 404


def test_delete_instance_204(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})
    use_pool(lambda q, a: {"id": INST_ID})
    resp = client.delete(f"/catalog/instances/{INST_ID}")
    assert resp.status_code == 204


def test_delete_instance_referenced_by_loan_409(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        raise asyncpg.ForeignKeyViolationError("loan references instance")

    use_pool(handler)
    resp = client.delete(f"/catalog/instances/{INST_ID}")
    assert resp.status_code == 409
