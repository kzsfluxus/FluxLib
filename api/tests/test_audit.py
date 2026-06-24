"""Audit-napló (1.10) tesztjei — DB nélkül.

Három réteg:

- :func:`record_audit` best-effort viselkedése (a hiba nem terjed tovább);
- a ``GET /audit`` végpont jogosultság-ellenőrzése és lekérdezése;
- egy integrációs ellenőrzés: egy írási művelet (olvasó-rögzítés) valóban
  beszúr egy ``audit_log`` sort.
"""

import asyncio
from datetime import datetime, timezone

import audit
from deps import get_current_user

UTC = timezone.utc
USER_ID = "11111111-1111-1111-1111-111111111111"
READER_ID = "22222222-2222-2222-2222-222222222222"


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": USER_ID, "username": "teszt", "role": "x", "permissions": set(permissions),
    }


# --- record_audit: best-effort -------------------------------------------

class _CapturePool:
    """Az ``execute`` hívásokat (query, args) listába gyűjti."""

    def __init__(self):
        self.calls = []

    async def execute(self, query, *args):
        self.calls.append((query, args))


class _FailingPool:
    async def execute(self, query, *args):
        raise RuntimeError("adatbázis elérhetetlen")


def test_record_audit_inserts_row():
    pool = _CapturePool()
    asyncio.run(
        audit.record_audit(
            pool,
            actor_user_id=USER_ID,
            action=audit.LOAN_CREATE,
            entity_type=audit.ENTITY_LOAN,
            entity_id=READER_ID,
            details={"foo": "bar"},
        )
    )
    assert len(pool.calls) == 1
    query, args = pool.calls[0]
    assert "INSERT INTO audit_log" in query
    # actor, action, entity_type, entity_id, details(JSON)
    assert args[0] == USER_ID
    assert args[1] == audit.LOAN_CREATE
    assert args[2] == audit.ENTITY_LOAN
    assert args[3] == READER_ID
    assert '"foo": "bar"' in args[4]


def test_record_audit_is_best_effort():
    # A napló írásának hibája nem terjedhet tovább a fő műveletre.
    asyncio.run(
        audit.record_audit(
            _FailingPool(), actor_user_id=USER_ID, action=audit.AUTH_LOGIN
        )
    )


def test_record_audit_handles_none_actor_and_details():
    pool = _CapturePool()
    asyncio.run(audit.record_audit(pool, action=audit.OVERDUE_RUN))
    query, args = pool.calls[0]
    assert args[0] is None  # actor_user_id
    assert args[3] is None  # entity_id
    assert args[4] is None  # details


# --- GET /audit: jogosultság + lekérdezés --------------------------------

def test_list_audit_unauthenticated_401(client):
    assert client.get("/audit").status_code == 401


def test_list_audit_forbidden_without_user_manage(app, client):
    _override_user(app, {"LOAN_MANAGE"})
    assert client.get("/audit").status_code == 403


def _audit_row(**over):
    row = {
        "id": 1,
        "actor_user_id": USER_ID,
        "action": audit.LOAN_CREATE,
        "entity_type": audit.ENTITY_LOAN,
        "entity_id": READER_ID,
        "details": {"reader_id": READER_ID},
        "created_at": datetime(2026, 6, 24, 10, 0, tzinfo=UTC),
    }
    row.update(over)
    return row


def test_list_audit_returns_entries(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    use_pool(lambda q, a: [_audit_row(), _audit_row(id=2, action=audit.LOAN_RETURN)])
    resp = client.get("/audit")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 2
    assert body[0]["action"] == audit.LOAN_CREATE
    assert body[0]["details"] == {"reader_id": READER_ID}


def test_list_audit_filters_passed_through(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    captured = {}

    def handler(query, args):
        captured["args"] = args
        return []

    use_pool(handler)
    resp = client.get(
        "/audit", params={"action": audit.LOAN_CREATE, "entity_type": audit.ENTITY_LOAN}
    )
    assert resp.status_code == 200
    assert captured["args"][0] == audit.LOAN_CREATE
    assert captured["args"][1] == audit.ENTITY_LOAN


# --- Integráció: írási művelet auditálódik -------------------------------

def test_create_reader_writes_audit(app, client, use_pool):
    _override_user(app, {"READER_WRITE"})
    audit_calls = []

    def handler(query, args):
        if "INSERT INTO audit_log" in query:
            audit_calls.append(args)
            return None
        if "INSERT INTO readers" in query:
            return {
                "id": READER_ID,
                "full_name": "Teszt Olvasó",
                "birth_date": None,
                "email": None,
                "phone": None,
                "address": None,
                "membership_status": "active",
                "guardian_id": None,
                "registered_at": "2026-06-24T10:00:00+00:00",
            }
        return None

    use_pool(handler)
    resp = client.post("/readers", json={"full_name": "Teszt Olvasó"})
    assert resp.status_code == 201
    # Pontosan egy audit-bejegyzés keletkezett, READER_CREATE művelettel.
    assert len(audit_calls) == 1
    assert audit_calls[0][1] == audit.READER_CREATE
