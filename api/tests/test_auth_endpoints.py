"""A login végpont és az RBAC (require_permission) tesztjei — DB nélkül.

A login a FakePool ``fetchrow``-jából kapja a felhasználót; az RBAC-tesztek a
``get_current_user`` függőséget írják felül, így a tényleges jogosultság-logikát
(403 vs. 200) közvetlenül ellenőrzik.
"""

from deps import get_current_user
from security import hash_password


# --- Login ---------------------------------------------------------------

def test_login_success_returns_token(client, use_pool):
    pw_hash = hash_password("titok")

    def handler(query, args):
        # args[0] a username
        if args[0] == "admin":
            return {"id": "00000000-0000-0000-0000-000000000001",
                    "password_hash": pw_hash, "is_active": True}
        return None

    use_pool(handler)
    resp = client.post("/auth/login", data={"username": "admin", "password": "titok"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]


def test_login_wrong_password_401(client, use_pool):
    pw_hash = hash_password("titok")
    use_pool(lambda q, a: {"id": "x", "password_hash": pw_hash, "is_active": True})
    resp = client.post("/auth/login", data={"username": "admin", "password": "rossz"})
    assert resp.status_code == 401


def test_login_unknown_user_401(client, use_pool):
    use_pool(lambda q, a: None)
    resp = client.post("/auth/login", data={"username": "nincs", "password": "akarmi"})
    assert resp.status_code == 401


def test_login_inactive_user_401(client, use_pool):
    pw_hash = hash_password("titok")
    use_pool(lambda q, a: {"id": "x", "password_hash": pw_hash, "is_active": False})
    resp = client.post("/auth/login", data={"username": "admin", "password": "titok"})
    assert resp.status_code == 401


# --- RBAC: require_permission -------------------------------------------

def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


def test_protected_allows_with_permission(app, client):
    _override_user(app, {"USER_MANAGE"})
    resp = client.get("/auth/protected")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_protected_forbidden_without_permission(app, client):
    _override_user(app, {"CATALOG_READ"})  # van token, de nincs USER_MANAGE
    resp = client.get("/auth/protected")
    assert resp.status_code == 403


def test_protected_unauthenticated_401(client):
    # Nincs token és nincs override → 401 (Bearer hiányzik).
    resp = client.get("/auth/protected")
    assert resp.status_code == 401


def test_me_returns_current_user(app, client):
    _override_user(app, {"CATALOG_READ", "READER_READ"})
    resp = client.get("/auth/me")
    assert resp.status_code == 200
    body = resp.json()
    assert body["username"] == "teszt"
    assert body["permissions"] == ["CATALOG_READ", "READER_READ"]
