"""Előjegyzés (1.6) tesztjei — DB nélkül.

A cím szintű sorba állást, a duplikátum-tiltást és a lemondást fedik le, a
``FakePool`` + ``get_current_user`` override párossal.
"""

from deps import get_current_user

REC_ID = "33333333-3333-3333-3333-333333333333"
READER_ID = "22222222-2222-2222-2222-222222222222"
RES_ID = "77777777-7777-7777-7777-777777777777"


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


def _res_row(**over):
    row = {
        "id": RES_ID,
        "bibliographic_record_id": REC_ID,
        "reader_id": READER_ID,
        "reserved_at": "2026-06-24T10:00:00+00:00",
        "status": "waiting",
        "queue_position": 1,
    }
    row.update(over)
    return row


def _create_handler(dup=None, active_count=0, record=True, reader_status="active"):
    def handler(query, args):
        if "FROM bibliographic_records" in query:
            return {"id": REC_ID} if record else None
        if "FROM readers WHERE id" in query:
            return {"membership_status": reader_status}
        if "reader_id = $2" in query:
            return dup  # fetchval: dup ellenőrzés
        if "count(*)" in query:
            return active_count
        if "INSERT INTO reservations" in query:
            return _res_row(queue_position=active_count + 1)
        return None

    return handler


# --- Jogosultságok -------------------------------------------------------

def test_create_reservation_unauthenticated_401(client):
    resp = client.post(
        "/reservations",
        json={"bibliographic_record_id": REC_ID, "reader_id": READER_ID},
    )
    assert resp.status_code == 401


def test_create_reservation_forbidden_without_manage(app, client):
    _override_user(app, {"CATALOG_READ"})
    resp = client.post(
        "/reservations",
        json={"bibliographic_record_id": REC_ID, "reader_id": READER_ID},
    )
    assert resp.status_code == 403


# --- Létrehozás ----------------------------------------------------------

def test_create_reservation_success_queue_position(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(_create_handler(active_count=2))  # ketten várnak → 3. helyre kerül
    resp = client.post(
        "/reservations",
        json={"bibliographic_record_id": REC_ID, "reader_id": READER_ID},
    )
    assert resp.status_code == 201
    assert resp.json()["queue_position"] == 3


def test_create_reservation_unknown_record_404(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(_create_handler(record=False))
    resp = client.post(
        "/reservations",
        json={"bibliographic_record_id": REC_ID, "reader_id": READER_ID},
    )
    assert resp.status_code == 404


def test_create_reservation_inactive_reader_409(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(_create_handler(reader_status="expired"))
    resp = client.post(
        "/reservations",
        json={"bibliographic_record_id": REC_ID, "reader_id": READER_ID},
    )
    assert resp.status_code == 409


def test_create_reservation_duplicate_409(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(_create_handler(dup=1))  # már van aktív előjegyzése
    resp = client.post(
        "/reservations",
        json={"bibliographic_record_id": REC_ID, "reader_id": READER_ID},
    )
    assert resp.status_code == 409


# --- Lekérdezés ----------------------------------------------------------

def test_list_reservations_for_record(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(
        lambda q, a: [_res_row(), _res_row(id="x", reader_id="y", queue_position=2)]
    )
    resp = client.get(f"/reservations/records/{REC_ID}")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


# --- Lemondás ------------------------------------------------------------

def test_cancel_reservation_success(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})

    def handler(query, args):
        if "UPDATE reservations" in query:
            return _res_row(status="cancelled")
        if "SELECT status FROM reservations" in query:
            return {"status": "waiting"}
        return None

    use_pool(handler)
    resp = client.post(f"/reservations/{RES_ID}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"


def test_cancel_reservation_not_found_404(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(lambda q, a: None)
    resp = client.post(f"/reservations/{RES_ID}/cancel")
    assert resp.status_code == 404


def test_cancel_reservation_already_fulfilled_409(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(lambda q, a: {"status": "fulfilled"})
    resp = client.post(f"/reservations/{RES_ID}/cancel")
    assert resp.status_code == 409
