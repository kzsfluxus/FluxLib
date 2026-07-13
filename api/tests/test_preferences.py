"""Olvasói preferencia-embedding (3.1) tesztjei.

A tiszta aggregációs logika (időbeli lecsengés, súlyozott átlag, normalizálás)
DB nélkül fut; a végpontok és a kölcsönzés-hook a ``FakePool``-lal, a szokásos
``dependency_overrides`` mintával.
"""

from datetime import datetime, timedelta, timezone

import pytest

from deps import get_current_user
from embeddings import parse_vector, to_vector_literal
from preferences import aggregate_preference, recency_weight

READER_ID = "44444444-4444-4444-4444-444444444444"
NOW = datetime(2026, 7, 13, 12, 0, tzinfo=timezone.utc)


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


def _history_row(embedding, *, days_ago=0.0, base_weight=1.0):
    return {
        "embedding": to_vector_literal(embedding),
        "event_time": NOW - timedelta(days=days_ago),
        "base_weight": base_weight,
    }


# --- Tiszta segédfüggvények ---------------------------------------------

def test_parse_vector_roundtrip():
    vec = [0.25, -1.5, 0.0]
    assert parse_vector(to_vector_literal(vec)) == vec


def test_recency_weight_now_is_one():
    assert recency_weight(NOW, NOW, half_life_days=180) == pytest.approx(1.0)


def test_recency_weight_halves_per_half_life():
    past = NOW - timedelta(days=180)
    assert recency_weight(past, NOW, half_life_days=180) == pytest.approx(0.5)
    older = NOW - timedelta(days=360)
    assert recency_weight(older, NOW, half_life_days=180) == pytest.approx(0.25)


def test_recency_weight_future_clamped():
    future = NOW + timedelta(days=10)
    assert recency_weight(future, NOW, half_life_days=180) == pytest.approx(1.0)


def test_aggregate_preference_empty_is_none():
    assert aggregate_preference([]) is None
    assert aggregate_preference([([1.0, 0.0], 0.0)]) is None


def test_aggregate_preference_is_unit_vector():
    vec = aggregate_preference([([3.0, 4.0], 1.0)])
    assert vec == pytest.approx([0.6, 0.8])
    norm = sum(x * x for x in vec) ** 0.5
    assert norm == pytest.approx(1.0)


def test_aggregate_preference_weighting():
    # A nagyobb súlyú irány dominál: 3:1 arányban az x-tengely felé húz.
    vec = aggregate_preference([([1.0, 0.0], 3.0), ([0.0, 1.0], 1.0)])
    assert vec[0] > vec[1] > 0


def test_aggregate_preference_zero_norm_is_none():
    # Kioltó vektorok: az összeg nullvektor, nincs értelmes preferencia.
    assert aggregate_preference([([1.0, 0.0], 1.0), ([-1.0, 0.0], 1.0)]) is None


# --- GET /readers/{id}/preference ----------------------------------------

def test_get_preference_unauthenticated_401(client):
    resp = client.get(f"/readers/{READER_ID}/preference")
    assert resp.status_code == 401


def test_get_preference_not_found(app, client, use_pool):
    _override_user(app, {"READER_READ"})
    use_pool(lambda query, args: None)
    resp = client.get(f"/readers/{READER_ID}/preference")
    assert resp.status_code == 404


def test_get_preference_returns_vector(app, client, use_pool):
    _override_user(app, {"READER_READ"})

    def handler(query, args):
        return {
            "id": READER_ID,
            "embedding": "[0.6,0.8]",
            "preference_updated_at": "2026-07-13T12:00:00+00:00",
        }

    use_pool(handler)
    resp = client.get(f"/readers/{READER_ID}/preference")
    assert resp.status_code == 200
    body = resp.json()
    assert body["reader_id"] == READER_ID
    assert body["embedding"] == [0.6, 0.8]
    assert body["updated_at"] == "2026-07-13T12:00:00+00:00"


def test_get_preference_without_history_is_null(app, client, use_pool):
    _override_user(app, {"READER_READ"})
    use_pool(lambda query, args: {
        "id": READER_ID, "embedding": None, "preference_updated_at": None,
    })
    resp = client.get(f"/readers/{READER_ID}/preference")
    assert resp.status_code == 200
    assert resp.json()["embedding"] is None


# --- POST /readers/{id}/preference/rebuild --------------------------------

def test_rebuild_forbidden_without_write(app, client):
    _override_user(app, {"READER_READ"})
    resp = client.post(f"/readers/{READER_ID}/preference/rebuild")
    assert resp.status_code == 403


def test_rebuild_reader_not_found(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})
    use_pool(lambda query, args: None)
    resp = client.post(f"/readers/{READER_ID}/preference/rebuild")
    assert resp.status_code == 404


def test_rebuild_computes_and_stores_vector(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})
    captured = {}

    def handler(query, args):
        if "SELECT id FROM readers" in query:
            return {"id": READER_ID}
        if "FROM loans l" in query:  # előzmény-lekérdezés
            return [
                _history_row([1.0, 0.0]),
                _history_row([0.0, 1.0], days_ago=180, base_weight=0.5),
            ]
        if "SET preference_embedding" in query:
            captured["vector"] = args[0]
            captured["reader_id"] = args[1]
        return None

    use_pool(handler)
    resp = client.post(f"/readers/{READER_ID}/preference/rebuild")
    assert resp.status_code == 200
    assert resp.json() == {"reader_id": READER_ID, "events": 2, "updated": True}
    # Friss kölcsönzés (1.0) vs. fél-életnyi idős előjegyzés (0.5 × 0.5):
    # a mentett egységvektor az első irány felé húz.
    vec = parse_vector(captured["vector"])
    assert vec[0] > vec[1] > 0
    assert sum(x * x for x in vec) ** 0.5 == pytest.approx(1.0)


def test_rebuild_without_history_not_updated(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})

    def handler(query, args):
        if "SELECT id FROM readers" in query:
            return {"id": READER_ID}
        if "FROM loans l" in query:
            return []
        raise AssertionError(f"Váratlan lekérdezés: {query}")

    use_pool(handler)
    resp = client.post(f"/readers/{READER_ID}/preference/rebuild")
    assert resp.status_code == 200
    assert resp.json() == {"reader_id": READER_ID, "events": 0, "updated": False}


# --- POST /readers/preferences/rebuild (kötegelt) --------------------------

def test_rebuild_all_forbidden_without_write(app, client):
    _override_user(app, {"READER_READ"})
    resp = client.post("/readers/preferences/rebuild")
    assert resp.status_code == 403


def test_rebuild_all_processes_each_reader(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})

    def handler(query, args):
        if "SELECT DISTINCT reader_id" in query:
            return [{"id": "r1"}, {"id": "r2"}]
        if "FROM loans l" in query:
            # r1-nek van előzménye, r2-nek nincs.
            return [_history_row([1.0, 0.0])] if args[0] == "r1" else []
        return None

    use_pool(handler)
    resp = client.post("/readers/preferences/rebuild")
    assert resp.status_code == 200
    assert resp.json() == {"processed": 2, "updated": 1}


# --- Kölcsönzés-hook: a preferencia frissül a kölcsönzés után --------------

def test_create_loan_refreshes_preference(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    captured = {}

    def handler(query, args):
        if "SELECT id, status FROM book_instances" in query:
            return {"id": "i1", "status": "available"}
        if "FROM readers WHERE id" in query:
            return {
                "id": READER_ID, "birth_date": None, "guardian_id": None,
                "membership_status": "active",
            }
        if "INSERT INTO loans" in query:
            return {
                "id": "l1", "book_instance_id": "i1", "reader_id": READER_ID,
                "branch_id": None, "loan_date": "2026-07-13T12:00:00+00:00",
                "due_date": "2026-08-10T12:00:00+00:00", "return_date": None,
                "renewed_count": 0, "overdue_fee": 0, "fee_paid": False,
                "is_returned": False,
            }
        if "FROM loans l" in query:  # preferencia-előzmények (3.1)
            return [_history_row([1.0, 0.0])]
        if "SET preference_embedding" in query:
            captured["vector"] = args[0]
        return None

    use_pool(handler)
    resp = client.post("/loans", json={
        "book_instance_id": "11111111-1111-1111-1111-111111111111",
        "reader_id": READER_ID,
    })
    assert resp.status_code == 201
    assert parse_vector(captured["vector"]) == pytest.approx([1.0, 0.0])
