"""Kölcsönzési modul (1.6) tesztjei — DB nélkül.

A határidő-/hosszabbítás-logika tiszta függvényként közvetlenül; a végpontok a
``FakePool`` + ``get_current_user`` override párossal, query-alapú dispatcherrel.
"""

from datetime import datetime, timedelta, timezone

from deps import get_current_user
from routers.loans import (
    MAX_RENEWALS,
    can_renew,
    compute_due_date,
    renew_due_date,
)

UTC = timezone.utc
INST_ID = "33333333-3333-3333-3333-333333333333"
READER_ID = "22222222-2222-2222-2222-222222222222"
GUARDIAN_ID = "11111111-1111-1111-1111-111111111111"
LOAN_ID = "66666666-6666-6666-6666-666666666666"

ADULT_BD = datetime(1990, 1, 1).date()
MINOR_BD = datetime(2015, 5, 10).date()
DUE = datetime(2026, 7, 22, tzinfo=UTC)


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


def _loan_row(**over):
    row = {
        "id": LOAN_ID,
        "book_instance_id": INST_ID,
        "reader_id": READER_ID,
        "branch_id": None,
        "loan_date": datetime(2026, 6, 24, tzinfo=UTC),
        "due_date": DUE,
        "return_date": None,
        "renewed_count": 0,
        "overdue_fee": 0,
        "fee_paid": False,
        "is_returned": False,
    }
    row.update(over)
    return row


# --- Tiszta üzleti logika -----------------------------------------------

def test_compute_due_date():
    start = datetime(2026, 6, 24, tzinfo=UTC)
    assert compute_due_date(start, 28) == start + timedelta(days=28)


def test_renew_due_date_extends_from_future_due():
    now = datetime(2026, 6, 24, tzinfo=UTC)
    future_due = datetime(2026, 7, 1, tzinfo=UTC)
    # A még le nem járt határidőtől számol.
    assert renew_due_date(future_due, now, 28) == future_due + timedelta(days=28)


def test_renew_due_date_extends_from_now_when_overdue():
    now = datetime(2026, 6, 24, tzinfo=UTC)
    past_due = datetime(2026, 6, 1, tzinfo=UTC)
    # Lejárt határidő esetén a maitól számol.
    assert renew_due_date(past_due, now, 28) == now + timedelta(days=28)


def test_can_renew():
    assert can_renew(0) is True
    assert can_renew(MAX_RENEWALS) is False


# --- Jogosultságok -------------------------------------------------------

def test_create_loan_unauthenticated_401(client):
    resp = client.post(
        "/loans", json={"book_instance_id": INST_ID, "reader_id": READER_ID}
    )
    assert resp.status_code == 401


def test_create_loan_forbidden_without_manage(app, client):
    _override_user(app, {"CATALOG_READ"})
    resp = client.post(
        "/loans", json={"book_instance_id": INST_ID, "reader_id": READER_ID}
    )
    assert resp.status_code == 403


# --- Kölcsönzés ----------------------------------------------------------

def _create_handler(instance=None, reader=None):
    inst = instance or {"id": INST_ID, "status": "available"}
    rdr = reader or {
        "id": READER_ID, "birth_date": ADULT_BD,
        "guardian_id": None, "membership_status": "active",
    }

    def handler(query, args):
        if "FROM book_instances WHERE id" in query:
            return inst
        if "FROM readers WHERE id" in query:
            return rdr
        if "INSERT INTO loans" in query:
            return _loan_row()
        return None

    return handler


def test_create_loan_success_sets_on_loan(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(_create_handler())
    resp = client.post(
        "/loans", json={"book_instance_id": INST_ID, "reader_id": READER_ID}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["is_returned"] is False
    assert body["book_instance_id"] == INST_ID


def test_create_loan_instance_not_found_404(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(lambda q, a: None)
    resp = client.post(
        "/loans", json={"book_instance_id": INST_ID, "reader_id": READER_ID}
    )
    assert resp.status_code == 404


def test_create_loan_instance_not_available_409(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(_create_handler(instance={"id": INST_ID, "status": "on_loan"}))
    resp = client.post(
        "/loans", json={"book_instance_id": INST_ID, "reader_id": READER_ID}
    )
    assert resp.status_code == 409


def test_create_loan_reader_not_found_404(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})

    def handler(query, args):
        if "FROM book_instances WHERE id" in query:
            return {"id": INST_ID, "status": "available"}
        return None  # reader nincs

    use_pool(handler)
    resp = client.post(
        "/loans", json={"book_instance_id": INST_ID, "reader_id": READER_ID}
    )
    assert resp.status_code == 404


def test_create_loan_reader_inactive_409(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    reader = {
        "id": READER_ID, "birth_date": ADULT_BD,
        "guardian_id": None, "membership_status": "suspended",
    }
    use_pool(_create_handler(reader=reader))
    resp = client.post(
        "/loans", json={"book_instance_id": INST_ID, "reader_id": READER_ID}
    )
    assert resp.status_code == 409


def test_create_loan_minor_without_guardian_422(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    reader = {
        "id": READER_ID, "birth_date": MINOR_BD,
        "guardian_id": None, "membership_status": "active",
    }
    use_pool(_create_handler(reader=reader))
    resp = client.post(
        "/loans", json={"book_instance_id": INST_ID, "reader_id": READER_ID}
    )
    assert resp.status_code == 422


def test_create_loan_minor_with_guardian_succeeds(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    reader = {
        "id": READER_ID, "birth_date": MINOR_BD,
        "guardian_id": GUARDIAN_ID, "membership_status": "active",
    }
    use_pool(_create_handler(reader=reader))
    resp = client.post(
        "/loans", json={"book_instance_id": INST_ID, "reader_id": READER_ID}
    )
    assert resp.status_code == 201


# --- Visszavétel ---------------------------------------------------------

def test_return_loan_success(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})

    def handler(query, args):
        if "UPDATE loans SET is_returned" in query:
            return _loan_row(is_returned=True, return_date=datetime(2026, 6, 25, tzinfo=UTC))
        if "FROM loans WHERE id" in query:
            return {"id": LOAN_ID, "is_returned": False, "book_instance_id": INST_ID}
        return None

    use_pool(handler)
    resp = client.post(f"/loans/{LOAN_ID}/return")
    assert resp.status_code == 200
    assert resp.json()["is_returned"] is True


def test_return_loan_not_found_404(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(lambda q, a: None)
    resp = client.post(f"/loans/{LOAN_ID}/return")
    assert resp.status_code == 404


def test_return_loan_already_returned_409(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(
        lambda q, a: {"id": LOAN_ID, "is_returned": True, "book_instance_id": INST_ID}
    )
    resp = client.post(f"/loans/{LOAN_ID}/return")
    assert resp.status_code == 409


# --- Hosszabbítás --------------------------------------------------------

def _renew_handler(loan_over=None, waiting=None):
    loan = {
        "id": LOAN_ID, "due_date": DUE, "renewed_count": 0,
        "is_returned": False, "book_instance_id": INST_ID,
    }
    if loan_over:
        loan.update(loan_over)

    def handler(query, args):
        if "UPDATE loans" in query:
            return _loan_row(renewed_count=loan["renewed_count"] + 1)
        if "FROM reservations" in query:
            return waiting  # fetchval: 1 vagy None
        if "FROM loans WHERE id" in query:
            return loan
        return None

    return handler


def test_renew_loan_success(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(_renew_handler())
    resp = client.post(f"/loans/{LOAN_ID}/renew")
    assert resp.status_code == 200
    assert resp.json()["renewed_count"] == 1


def test_renew_loan_not_found_404(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(lambda q, a: None)
    resp = client.post(f"/loans/{LOAN_ID}/renew")
    assert resp.status_code == 404


def test_renew_loan_returned_409(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(_renew_handler(loan_over={"is_returned": True}))
    resp = client.post(f"/loans/{LOAN_ID}/renew")
    assert resp.status_code == 409


def test_renew_loan_max_reached_409(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(_renew_handler(loan_over={"renewed_count": MAX_RENEWALS}))
    resp = client.post(f"/loans/{LOAN_ID}/renew")
    assert resp.status_code == 409


def test_renew_loan_blocked_by_reservation_409(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(_renew_handler(waiting=1))  # van váró előjegyzés
    resp = client.post(f"/loans/{LOAN_ID}/renew")
    assert resp.status_code == 409


# --- Lista ---------------------------------------------------------------

def test_list_loans(app, client, use_pool):
    _override_user(app, {"LOAN_MANAGE"})
    use_pool(lambda q, a: [_loan_row(), _loan_row(id="x")])
    resp = client.get("/loans")
    assert resp.status_code == 200
    assert len(resp.json()) == 2
