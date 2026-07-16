"""Tartalomkinyerés (4.2) tesztjei — hálózat és élő adatbázis nélkül.

Az ``extract_content`` valódi trafilaturával fut minta-HTML-en (a kinyerés
determinisztikus); a ``run_extraction`` a 4.1-es ``run_archive``-val előállított
valódi WARC-ból dolgozik (``httpx.MockTransport`` + ``tmp_path``), így a két
fázis illesztését is lefedi. A szerződés: a WARC-ból tiszta szöveg és metaadat
áll elő, tárolva; az újrafuttatás idempotens; a nem-HTML és az üres kimenetel
is rögzül; a hiányzó WARC csak naplózódik (sor nélkül).
"""

import asyncio
import json

import httpx

from archive import run_archive
from conftest import FakePool
from deps import get_current_user
from extract import extract_content, run_extraction

DOC_ID = "66666666-6666-6666-6666-666666666666"

ARTICLE_HTML = """<html><head><title>Próba cikk — Példa Hírek</title>
<meta name="author" content="Kovács Anna">
<meta property="article:published_time" content="2026-07-01">
</head><body>
<nav><a href="/">Főoldal</a> | <a href="/hirek">Hírek</a></nav>
<article><h1>Próba cikk</h1>
<p>Ez az első bekezdés, amely a cikk fő szövegéhez tartozik és elég hosszú
ahhoz, hogy a kinyerő megtartsa.</p>
<p>Ez a második bekezdés, további érdemi tartalommal az árvíztűrő
tükörfúrógépről.</p>
</article>
<footer>© 2026 Példa Hírek — minden jog fenntartva</footer>
</body></html>"""


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


# --- extract_content (tiszta függvény, valódi trafilatura) -------------------

def test_extract_content_main_text_without_boilerplate():
    result = extract_content(ARTICLE_HTML, url="https://example.hu/proba")
    assert result is not None
    assert result["title"] == "Próba cikk"
    # A fő szöveg megvan, a navigáció és a lábléc nincs benne.
    assert "árvíztűrő" in result["text"]
    assert "Főoldal" not in result["text"]
    assert "jog fenntartva" not in result["text"]


def test_extract_content_metadata_without_text_body():
    result = extract_content(ARTICLE_HTML, url="https://example.hu/proba")
    assert result["metadata"]["author"] == "Kovács Anna"
    assert result["metadata"]["date"] == "2026-07-01"
    # A szövegtörzs nem duplikálódik a metaadatban.
    assert "text" not in result["metadata"]
    assert "raw_text" not in result["metadata"]


def test_extract_content_no_content_is_none():
    assert extract_content("<html><head><title>Üres</title></head></html>") is None


# --- run_extraction (WARC → tárolt dokumentum) --------------------------------

def _crawl_fixture(tmp_path, responses):
    """Valódi WARC előállítása a 4.1-es run_archive-val; visszaadja a
    naplósorokból felépített capture-öket a kinyerő SELECT-jéhez."""

    def respond(request):
        body, content_type = responses[str(request.url)]
        return httpx.Response(200, headers={"Content-Type": content_type}, content=body)

    targets = [
        {"id": f"tgt-{i}", "url": url} for i, url in enumerate(sorted(responses))
    ]
    inserts = []

    def handler(query, args):
        if "FROM archive_targets" in query:
            return targets
        if "INSERT INTO archive_captures" in query:
            inserts.append(args)
        return None

    asyncio.run(
        run_archive(
            FakePool(handler),
            transport=httpx.MockTransport(respond),
            archive_dir=tmp_path,
        )
    )
    # A naplósor oszlopai (lásd archive._log_capture): target_id, url, status,
    # http_status, content_type, content_length, warc_file, warc_record_id, error.
    return [
        {
            "id": i + 1,
            "url": args[1],
            "content_type": args[4],
            "warc_file": args[6],
            "warc_record_id": args[7],
        }
        for i, args in enumerate(inserts)
    ]


def _extraction_pool(captures, documents):
    def handler(query, args):
        if "FROM archive_captures" in query:
            return captures
        if "INSERT INTO archive_documents" in query:
            documents.append(args)
        return None

    return FakePool(handler)


def test_run_extraction_stores_text_and_metadata(tmp_path):
    captures = _crawl_fixture(
        tmp_path,
        {"https://example.hu/proba": (ARTICLE_HTML.encode(), "text/html; charset=utf-8")},
    )
    documents = []
    summary = asyncio.run(
        run_extraction(_extraction_pool(captures, documents), archive_dir=tmp_path)
    )
    assert summary == {
        "scanned": 1, "extracted": 1, "empty": 0, "unsupported": 0, "missing_warc": 0,
    }
    # A tárolt sor: capture_id, url, title, text, metadata (JSON), status.
    capture_id, url, title, text, metadata, doc_status = documents[0]
    assert capture_id == captures[0]["id"]
    assert url == "https://example.hu/proba"
    assert title == "Próba cikk"
    assert "árvíztűrő" in text and "Főoldal" not in text
    assert json.loads(metadata)["author"] == "Kovács Anna"
    assert doc_status == "extracted"


def test_run_extraction_mixed_outcomes(tmp_path):
    captures = _crawl_fixture(
        tmp_path,
        {
            "https://example.hu/cikk": (ARTICLE_HTML.encode(), "text/html"),
            "https://example.hu/kep": (b"\x89PNG...", "image/png"),
            "https://example.hu/ures": (
                b"<html><head><title>U</title></head></html>", "text/html",
            ),
        },
    )
    documents = []
    summary = asyncio.run(
        run_extraction(_extraction_pool(captures, documents), archive_dir=tmp_path)
    )
    assert summary["scanned"] == 3
    assert summary["extracted"] == 1
    assert summary["empty"] == 1
    assert summary["unsupported"] == 1
    # Minden kimenetel tárolódik — az újrafuttatás egyiket sem veszi elő újra.
    assert sorted(d[5] for d in documents) == ["empty", "extracted", "unsupported"]


def test_run_extraction_missing_warc_logs_without_row(tmp_path):
    captures = [
        {
            "id": 1,
            "url": "https://example.hu/",
            "content_type": "text/html",
            "warc_file": "fluxlib-nincs.warc.gz",
            "warc_record_id": "<urn:uuid:x>",
        }
    ]
    documents = []
    summary = asyncio.run(
        run_extraction(_extraction_pool(captures, documents), archive_dir=tmp_path)
    )
    # Hiányzó WARC: nem készül sor, így helyreállítás után újra sorra kerül.
    assert summary["missing_warc"] == 1
    assert documents == []


def test_run_extraction_nothing_pending():
    summary = asyncio.run(run_extraction(_extraction_pool([], [])))
    assert summary == {
        "scanned": 0, "extracted": 0, "empty": 0, "unsupported": 0, "missing_warc": 0,
    }


# --- Végpontok ----------------------------------------------------------------

def test_extract_run_unauthenticated_401(client):
    resp = client.post("/archive/extract/run")
    assert resp.status_code == 401


def test_extract_run_forbidden_without_user_manage(app, client):
    _override_user(app, {"CATALOG_WRITE"})
    resp = client.post("/archive/extract/run")
    assert resp.status_code == 403


def test_extract_run_empty_and_audited(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    audits = []

    def handler(query, args):
        if "FROM archive_captures" in query:
            return []
        if "INSERT INTO audit_log" in query:
            audits.append(args)
        return None

    use_pool(handler)
    resp = client.post("/archive/extract/run")
    assert resp.status_code == 200
    assert resp.json() == {
        "scanned": 0, "extracted": 0, "empty": 0, "unsupported": 0, "missing_warc": 0,
    }
    assert audits[0][1] == "ARCHIVE_EXTRACT_RUN"


DOC_ROW = {
    "id": DOC_ID,
    "capture_id": 7,
    "url": "https://example.hu/proba",
    "title": "Próba cikk",
    "status": "extracted",
    "text_chars": 180,
    "extracted_at": "2026-07-16 03:05:00+00",
}


def test_list_documents_summary_without_text(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    use_pool(lambda q, a: [DOC_ROW] if "FROM archive_documents" in q else None)
    resp = client.get("/archive/documents", params={"status": "extracted"})
    assert resp.status_code == 200
    body = resp.json()
    assert body[0]["title"] == "Próba cikk"
    assert body[0]["text_chars"] == 180
    assert "text" not in body[0]


def test_list_documents_forbidden_without_user_manage(app, client):
    # A lista admin-nézet (pipeline-állapot) — CATALOG_READ nem elég.
    _override_user(app, {"CATALOG_READ"})
    resp = client.get("/archive/documents")
    assert resp.status_code == 403


def test_get_document_full_content(app, client, use_pool):
    # A dokumentum-nézet a 4.6 kutatói irány: CATALOG_READ elég hozzá.
    _override_user(app, {"CATALOG_READ"})
    full = {
        **DOC_ROW,
        "text": "Próba cikk\nEz az első bekezdés…",
        "metadata": json.dumps({"author": "Kovács Anna", "language": "hu"}),
        # NLP-annotációk (4.4) + Dublin Core (4.5) — még nem futott: NULL.
        "keywords": None,
        "entities": None,
        "topic": None,
        "dublin_core": None,
    }
    use_pool(lambda q, a: full if "FROM archive_documents" in q else None)
    resp = client.get(f"/archive/documents/{DOC_ID}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["text"].startswith("Próba cikk")
    assert body["metadata"] == {"author": "Kovács Anna", "language": "hu"}


def test_get_missing_document_404(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    use_pool(lambda q, a: None)
    resp = client.get(f"/archive/documents/{DOC_ID}")
    assert resp.status_code == 404
