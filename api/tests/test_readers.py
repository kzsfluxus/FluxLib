"""Olvasókezelés (1.4) tesztjei — DB nélkül.

Az üzleti logika (életkor, kiskorúság, kezes-szabály) tiszta függvényként
közvetlenül tesztelhető; a végpontok a ``FakePool`` + ``get_current_user``
override párossal, valós adatbázis nélkül.
"""

from datetime import date

from deps import get_current_user
from routers.readers import compute_age, guardian_required, is_minor

TODAY = date(2026, 6, 24)
ADULT_BD = date(1990, 1, 1)
MINOR_BD = date(2015, 5, 10)
GUARDIAN_ID = "11111111-1111-1111-1111-111111111111"
READER_ID = "22222222-2222-2222-2222-222222222222"


# --- Tiszta üzleti logika -----------------------------------------------

def test_compute_age_before_and_after_birthday():
    # Születésnap még nem volt idén → eggyel kevesebb.
    assert compute_age(date(2000, 12, 31), today=TODAY) == 25
    # Pont a születésnapon → betöltött év.
    assert compute_age(date(2000, 6, 24), today=TODAY) == 26
    # Születésnap már elmúlt.
    assert compute_age(date(2000, 1, 1), today=TODAY) == 26


def test_compute_age_none_birth_date():
    assert compute_age(None, today=TODAY) is None


def test_is_minor():
    assert is_minor(date(2010, 1, 1), today=TODAY) is True
    assert is_minor(date(2008, 6, 24), today=TODAY) is False  # pont 18
    assert is_minor(None, today=TODAY) is False  # ismeretlen → nem kiskorú


def test_guardian_required_only_for_active_minor():
    assert guardian_required(MINOR_BD, "active", None, today=TODAY) is True
    assert guardian_required(MINOR_BD, "active", GUARDIAN_ID, today=TODAY) is False
    assert guardian_required(MINOR_BD, "suspended", None, today=TODAY) is False
    assert guardian_required(ADULT_BD, "active", None, today=TODAY) is False


# --- Segédletek a végpont-tesztekhez ------------------------------------

def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


def _reader_row(**over):
    row = {
        "id": READER_ID,
        "full_name": "Teszt Olvasó",
        "birth_date": ADULT_BD,
        "email": "olvaso@example.com",
        "phone": None,
        "address": None,
        "membership_status": "active",
        "guardian_id": None,
        "registered_at": "2026-06-24T10:00:00+00:00",
    }
    row.update(over)
    return row


# --- Jogosultságok -------------------------------------------------------

def test_create_unauthenticated_401(client):
    resp = client.post("/readers", json={"full_name": "X"})
    assert resp.status_code == 401


def test_create_forbidden_without_write(app, client):
    _override_user(app, {"READER_READ"})  # csak olvasás
    resp = client.post("/readers", json={"full_name": "X"})
    assert resp.status_code == 403


# --- Létrehozás + kiskorú-szabály ---------------------------------------

def test_create_adult_succeeds(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})
    use_pool(lambda q, a: _reader_row(birth_date=ADULT_BD))
    resp = client.post(
        "/readers",
        json={"full_name": "Felnőtt", "birth_date": "1990-01-01"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["is_minor"] is False
    assert body["age"] is not None


def test_create_minor_without_guardian_422(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})
    use_pool(lambda q, a: _reader_row())  # nem jutunk el az INSERT-ig
    resp = client.post(
        "/readers",
        json={"full_name": "Kiskorú", "birth_date": "2015-05-10"},
    )
    assert resp.status_code == 422


def test_create_minor_with_valid_guardian_201(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})

    def handler(query, args):
        if "SELECT id, birth_date FROM readers" in query:
            return {"id": GUARDIAN_ID, "birth_date": ADULT_BD}  # nagykorú kezes
        if "INSERT INTO readers" in query:
            return _reader_row(birth_date=MINOR_BD, guardian_id=GUARDIAN_ID)
        return None

    use_pool(handler)
    resp = client.post(
        "/readers",
        json={
            "full_name": "Kiskorú",
            "birth_date": "2015-05-10",
            "guardian_id": GUARDIAN_ID,
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["is_minor"] is True
    assert body["guardian_id"] == GUARDIAN_ID


def test_create_minor_with_minor_guardian_422(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})

    def handler(query, args):
        if "SELECT id, birth_date FROM readers" in query:
            return {"id": GUARDIAN_ID, "birth_date": MINOR_BD}  # kiskorú kezes
        return None

    use_pool(handler)
    resp = client.post(
        "/readers",
        json={
            "full_name": "Kiskorú",
            "birth_date": "2015-05-10",
            "guardian_id": GUARDIAN_ID,
        },
    )
    assert resp.status_code == 422


def test_create_with_nonexistent_guardian_422(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})

    def handler(query, args):
        if "SELECT id, birth_date FROM readers" in query:
            return None  # nincs ilyen kezes
        return None

    use_pool(handler)
    resp = client.post(
        "/readers",
        json={
            "full_name": "Kiskorú",
            "birth_date": "2015-05-10",
            "guardian_id": GUARDIAN_ID,
        },
    )
    assert resp.status_code == 422


# --- Lekérdezés ----------------------------------------------------------

def test_get_reader_found(app, client, use_pool):
    _override_user(app, {"READER_READ"})
    use_pool(lambda q, a: _reader_row())
    resp = client.get(f"/readers/{READER_ID}")
    assert resp.status_code == 200
    assert resp.json()["id"] == READER_ID


def test_get_reader_not_found_404(app, client, use_pool):
    _override_user(app, {"READER_READ"})
    use_pool(lambda q, a: None)
    resp = client.get(f"/readers/{READER_ID}")
    assert resp.status_code == 404


def test_list_readers(app, client, use_pool):
    _override_user(app, {"READER_READ"})
    use_pool(lambda q, a: [_reader_row(), _reader_row(id=GUARDIAN_ID)])
    resp = client.get("/readers")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


# --- Módosítás + törlés --------------------------------------------------

def test_update_reader_not_found_404(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})
    use_pool(lambda q, a: None)
    resp = client.patch(f"/readers/{READER_ID}", json={"phone": "123"})
    assert resp.status_code == 404


def test_update_reader_succeeds(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})

    def handler(query, args):
        if "UPDATE readers SET" in query and "'expired'" not in query:
            return _reader_row(phone="123")
        # SELECT current
        return _reader_row()

    use_pool(handler)
    resp = client.patch(f"/readers/{READER_ID}", json={"phone": "123"})
    assert resp.status_code == 200
    assert resp.json()["phone"] == "123"


def test_update_active_to_minor_without_guardian_422(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})
    # A jelenlegi olvasó felnőtt, kezes nélkül; most kiskorú dátumra módosítanánk.
    use_pool(lambda q, a: _reader_row(birth_date=ADULT_BD))
    resp = client.patch(
        f"/readers/{READER_ID}", json={"birth_date": "2015-05-10"}
    )
    assert resp.status_code == 422


def test_delete_reader_soft_204(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})
    use_pool(lambda q, a: {"id": READER_ID})
    resp = client.delete(f"/readers/{READER_ID}")
    assert resp.status_code == 204


def test_delete_reader_not_found_404(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})
    use_pool(lambda q, a: None)
    resp = client.delete(f"/readers/{READER_ID}")
    assert resp.status_code == 404
