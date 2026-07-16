"""Webarchívum (4.1) tesztjei — hálózat és élő adatbázis nélkül.

A letöltést ``httpx.MockTransport`` helyettesíti, a poolt a ``FakePool``; a
WARC-írást a warcio ``ArchiveIterator``-ával visszaolvasva ellenőrizzük. Itt a
*szerződést* nézzük: az URL-lista szabványos WARC-ba archiválódik, minden
letöltés naplózódik (a sikertelen is), és egy hibás URL nem állítja meg a
futást.
"""

import asyncio

import asyncpg
import httpx
from warcio.archiveiterator import ArchiveIterator

from archive import run_archive
from conftest import FakePool
from deps import get_current_user

TARGET_ID = "44444444-4444-4444-4444-444444444444"
TARGET_ID_2 = "55555555-5555-5555-5555-555555555555"


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


def _archive_pool(targets, captures):
    """FakePool: cél-lista a SELECT-re, naplósorok gyűjtése az INSERT-re."""

    def handler(query, args):
        if "FROM archive_targets" in query:
            return targets
        if "INSERT INTO archive_captures" in query:
            captures.append(args)
        return None

    return FakePool(handler)


def _mock_transport():
    """Egy működő és egy elérhetetlen webhely szimulálása."""

    def respond(request):
        if request.url.host == "ok.example":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html; charset=utf-8"},
                content=b"<html><body>Archivum proba</body></html>",
            )
        raise httpx.ConnectError("kapcsolat megtagadva")

    return httpx.MockTransport(respond)


# --- run_archive (crawl + WARC-írás) ----------------------------------------

def test_run_archive_writes_warc_and_logs(tmp_path):
    targets = [
        {"id": TARGET_ID, "url": "https://ok.example/oldal"},
        {"id": TARGET_ID_2, "url": "https://halott.example/"},
    ]
    captures = []
    summary = asyncio.run(
        run_archive(
            _archive_pool(targets, captures),
            transport=_mock_transport(),
            archive_dir=tmp_path,
        )
    )

    assert summary["targets"] == 2
    assert summary["archived"] == 1
    assert summary["failed"] == 1
    assert summary["warc_file"].startswith("fluxlib-")
    assert summary["warc_file"].endswith(".warc.gz")

    # A WARC állomány szabványos: warcinfo fejrekord + a válasz-rekord.
    with open(tmp_path / summary["warc_file"], "rb") as fh:
        records = list(ArchiveIterator(fh))
    assert [r.rec_type for r in records] == ["warcinfo", "response"]
    response_record = records[1]
    assert (
        response_record.rec_headers.get_header("WARC-Target-URI")
        == "https://ok.example/oldal"
    )

    # Minden letöltés naplózódott: siker HTTP-státusszal és rekord-azonosítóval,
    # hiba üzenettel — a hibás URL nem állította meg a futást.
    assert len(captures) == 2
    ok = next(c for c in captures if c[2] == "success")
    failed = next(c for c in captures if c[2] == "failed")
    assert ok[0] == TARGET_ID and ok[1] == "https://ok.example/oldal"
    assert ok[3] == 200                          # http_status
    assert ok[4].startswith("text/html")          # content_type
    assert ok[6] == summary["warc_file"]          # warc_file
    assert ok[7] and ok[7].startswith("<urn:")    # warc_record_id
    assert failed[0] == TARGET_ID_2
    assert failed[3] is None
    assert "ConnectError" in failed[8]            # error


def test_run_archive_payload_roundtrip(tmp_path):
    """Az archivált törzs bájtra pontosan visszaolvasható a WARC-ból."""
    targets = [{"id": TARGET_ID, "url": "https://ok.example/oldal"}]
    summary = asyncio.run(
        run_archive(
            _archive_pool(targets, []),
            transport=_mock_transport(),
            archive_dir=tmp_path,
        )
    )
    # A törzset iteráció közben kell kiolvasni: az ArchiveIterator stream-el.
    with open(tmp_path / summary["warc_file"], "rb") as fh:
        responses = [
            (r.http_headers.get_statuscode(), r.content_stream().read())
            for r in ArchiveIterator(fh)
            if r.rec_type == "response"
        ]
    assert responses == [("200", b"<html><body>Archivum proba</body></html>")]


def test_run_archive_no_targets_writes_nothing(tmp_path):
    summary = asyncio.run(
        run_archive(
            _archive_pool([], []),
            transport=_mock_transport(),
            archive_dir=tmp_path,
        )
    )
    assert summary == {"targets": 0, "archived": 0, "failed": 0, "warc_file": None}
    # Üres cél-lista mellett fájl sem készül.
    assert list(tmp_path.iterdir()) == []


# --- POST /archive/targets ---------------------------------------------------

TARGET_ROW = {
    "id": TARGET_ID,
    "url": "https://example.hu/hirek",
    "title": "Hírek",
    "is_active": True,
    "created_at": "2026-07-16 10:00:00+00",
}


def test_create_target_unauthenticated_401(client):
    resp = client.post("/archive/targets", json={"url": "https://example.hu/"})
    assert resp.status_code == 401


def test_create_target_forbidden_without_user_manage(app, client):
    _override_user(app, {"CATALOG_WRITE"})
    resp = client.post("/archive/targets", json={"url": "https://example.hu/"})
    assert resp.status_code == 403


def test_create_target_invalid_url_422(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    use_pool(lambda q, a: None)
    resp = client.post("/archive/targets", json={"url": "nem-url"})
    assert resp.status_code == 422


def test_create_target_created_and_audited(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    audits = []

    def handler(query, args):
        if "INSERT INTO archive_targets" in query:
            return TARGET_ROW
        if "INSERT INTO audit_log" in query:
            audits.append(args)
        return None

    use_pool(handler)
    resp = client.post(
        "/archive/targets", json={"url": "https://example.hu/hirek", "title": "Hírek"}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["url"] == "https://example.hu/hirek"
    assert body["is_active"] is True
    assert len(audits) == 1
    assert audits[0][1] == "ARCHIVE_TARGET_CREATE"


def test_create_duplicate_target_409(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})

    def handler(query, args):
        if "INSERT INTO archive_targets" in query:
            raise asyncpg.UniqueViolationError("duplikált url")
        return None

    use_pool(handler)
    resp = client.post("/archive/targets", json={"url": "https://example.hu/hirek"})
    assert resp.status_code == 409


# --- Cél-lista + módosítás + törlés ------------------------------------------

def test_list_targets(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    use_pool(lambda q, a: [TARGET_ROW] if "FROM archive_targets" in q else None)
    resp = client.get("/archive/targets")
    assert resp.status_code == 200
    assert resp.json()[0]["id"] == TARGET_ID


def test_update_target_pauses_archiving(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})

    def handler(query, args):
        if "UPDATE archive_targets" in query:
            return {**TARGET_ROW, "is_active": False}
        return None

    use_pool(handler)
    resp = client.patch(f"/archive/targets/{TARGET_ID}", json={"is_active": False})
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False


def test_update_missing_target_404(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    use_pool(lambda q, a: None)
    resp = client.patch(f"/archive/targets/{TARGET_ID}", json={"is_active": False})
    assert resp.status_code == 404


def test_delete_target_204(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})

    def handler(query, args):
        if "DELETE FROM archive_targets" in query:
            return {"id": TARGET_ID, "url": TARGET_ROW["url"]}
        return None

    use_pool(handler)
    resp = client.delete(f"/archive/targets/{TARGET_ID}")
    assert resp.status_code == 204


def test_delete_missing_target_404(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    use_pool(lambda q, a: None)
    resp = client.delete(f"/archive/targets/{TARGET_ID}")
    assert resp.status_code == 404


# --- POST /archive/run + GET /archive/captures --------------------------------

def test_run_requires_user_manage(app, client):
    _override_user(app, {"LOAN_MANAGE"})
    resp = client.post("/archive/run")
    assert resp.status_code == 403


def test_run_empty_target_list_summary(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    use_pool(lambda q, a: [] if "FROM archive_targets" in q else None)
    resp = client.post("/archive/run")
    assert resp.status_code == 200
    assert resp.json() == {
        "targets": 0, "archived": 0, "failed": 0, "warc_file": None,
    }


def test_list_captures_with_filters(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    seen_args = []

    def handler(query, args):
        if "FROM archive_captures" in query:
            seen_args.append(args)
            return [
                {
                    "id": 1,
                    "target_id": TARGET_ID,
                    "url": "https://example.hu/hirek",
                    "status": "success",
                    "http_status": 200,
                    "content_type": "text/html",
                    "content_length": 1234,
                    "warc_file": "fluxlib-20260716-030000.warc.gz",
                    "warc_record_id": "<urn:uuid:abc>",
                    "error": None,
                    "captured_at": "2026-07-16 03:00:01+00",
                }
            ]
        return None

    use_pool(handler)
    resp = client.get(
        "/archive/captures", params={"status": "success", "target_id": TARGET_ID}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body[0]["status"] == "success"
    assert body[0]["warc_file"] == "fluxlib-20260716-030000.warc.gz"
    # A szűrők paraméterként mennek a lekérdezésbe (target_id, status, limit, offset).
    assert len(seen_args[0]) == 4
