"""OCR (4.3) tesztjei — Tesseract bináris és élő adatbázis nélkül.

Az OCR-motort determinisztikus fake helyettesíti (a FakeEmbedder mintájára);
a PDF-eket valódi PyMuPDF állítja elő (szövegréteges + üres/„szkennelt"
oldal), a WARC-ot a 4.1-es ``run_archive``. A szerződés: képi anyagból
kereshető szöveg lesz — a PDF-szövegréteg OCR nélkül kerül át, a szkennelt
oldal/kép a motorral; a kimenetel a soron rögzül (idempotens újrafuttatás),
a hiányzó Tesseract pedig 503, átírt sor nélkül.
"""

import asyncio
import json

import fitz
import httpx

from archive import run_archive
from conftest import FakePool
from deps import get_current_user
from ocr import OCRUnavailableError, pdf_to_text, run_ocr


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


def fake_engine(png_bytes: bytes) -> str:
    return "Felismert szoveg a szkennelt oldalrol."


def _pdf(pages: list[str | None], title: str | None = None) -> bytes:
    """PDF előállítása: szöveg → szövegréteges oldal, None → üres („szkennelt")."""
    doc = fitz.open()
    if title:
        doc.set_metadata({"title": title})
    for content in pages:
        page = doc.new_page()
        if content:
            page.insert_text((72, 72), content)
    data = doc.tobytes()
    doc.close()
    return data


# --- pdf_to_text (tiszta függvény, valódi PyMuPDF + fake motor) ---------------

def test_pdf_text_layer_without_ocr():
    data = _pdf(["Beagyazott szovegreteg, elso oldal.", "Masodik oldal szovege."],
                title="Proba PDF")
    result = pdf_to_text(data, fake_engine)
    assert result["title"] == "Proba PDF"
    assert result["pages"] == 2
    assert result["ocr_pages"] == 0          # szövegréteg: OCR nem kellett
    assert "elso oldal" in result["text"] and "Masodik oldal" in result["text"]


def test_pdf_scanned_page_goes_through_ocr():
    data = _pdf(["Szovegreteges oldal.", None])   # a 2. oldal „szkennelt"
    result = pdf_to_text(data, fake_engine)
    assert result["ocr_pages"] == 1
    assert "Szovegreteges oldal." in result["text"]
    assert "Felismert szoveg" in result["text"]


def test_pdf_max_pages_limit():
    data = _pdf([f"Oldal {i}." for i in range(5)])
    result = pdf_to_text(data, fake_engine, max_pages=2)
    assert result["pages"] == 5
    assert "Oldal 1." in result["text"]
    assert "Oldal 4." not in result["text"]   # a limit fölötti oldal kimarad


# --- run_ocr (WARC → frissített dokumentum) -----------------------------------

def _crawl_fixture(tmp_path, responses):
    """WARC + capture-sorok előállítása a 4.1-es run_archive-val."""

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
    # Az OCR SELECT-je a documents+captures JOIN sorait várja.
    return [
        {
            "document_id": f"doc-{i}",
            "id": i + 1,
            "url": args[1],
            "content_type": args[4],
            "warc_file": args[6],
            "warc_record_id": args[7],
        }
        for i, args in enumerate(inserts)
    ]


def _ocr_pool(docs, updates):
    def handler(query, args):
        if "FROM archive_documents" in query:
            return docs
        if "UPDATE archive_documents" in query:
            updates.append(args)
        return None

    return FakePool(handler)


def test_run_ocr_pdf_and_image(tmp_path):
    docs = _crawl_fixture(
        tmp_path,
        {
            "https://example.hu/szkennelt.pdf": (_pdf([None]), "application/pdf"),
            "https://example.hu/reteges.pdf": (
                _pdf(["Beagyazott szoveg."]), "application/pdf",
            ),
            "https://example.hu/kep.png": (b"\x89PNG fake kepadat", "image/png"),
        },
    )
    updates = []
    summary = asyncio.run(
        run_ocr(_ocr_pool(docs, updates), archive_dir=tmp_path, ocr_engine=fake_engine)
    )
    assert summary["scanned"] == 3
    assert summary["ocr"] == 2           # szkennelt PDF + kép
    assert summary["text_layer"] == 1    # szövegréteges PDF, OCR nélkül
    assert summary["empty"] == 0

    # A frissítés oszlopai: id, status, title, text, metadata.
    by_status = {}
    for doc_id, doc_status, title, text, metadata in updates:
        by_status.setdefault(doc_status, []).append((text, json.loads(metadata)))
    assert "Felismert szoveg" in by_status["ocr"][0][0]
    layer_text, layer_meta = by_status["extracted"][0]
    assert "Beagyazott szoveg." in layer_text
    assert layer_meta["ocr_pages"] == 0
    assert layer_meta["ocr_langs"]        # a nyelv (hun) a metaadatban rögzül


def test_run_ocr_unreadable_image_marked_empty(tmp_path):
    """A hibás képadat terminális 'empty' — nem próbálkozik a végtelenségig."""

    def strict_engine(png_bytes: bytes) -> str:
        raise ValueError("nem kép")

    docs = _crawl_fixture(
        tmp_path, {"https://example.hu/rossz.png": (b"nem kep", "image/png")}
    )
    updates = []
    summary = asyncio.run(
        run_ocr(_ocr_pool(docs, updates), archive_dir=tmp_path, ocr_engine=strict_engine)
    )
    assert summary["empty"] == 1
    doc_id, doc_status, title, text, metadata = updates[0]
    assert doc_status == "empty"
    assert "ValueError" in json.loads(metadata)["error"]


def test_run_ocr_missing_tesseract_aborts_without_updates(tmp_path):
    """Hiányzó motor: konfigurációs hiba — semmi sem íródik át."""

    def unavailable_engine(png_bytes: bytes) -> str:
        raise OCRUnavailableError("tesseract is not installed")

    docs = _crawl_fixture(
        tmp_path, {"https://example.hu/kep.png": (b"\x89PNG adat", "image/png")}
    )
    updates = []
    try:
        asyncio.run(
            run_ocr(
                _ocr_pool(docs, updates), archive_dir=tmp_path,
                ocr_engine=unavailable_engine,
            )
        )
        raised = False
    except OCRUnavailableError:
        raised = True
    assert raised
    assert updates == []


def test_run_ocr_missing_warc_logs_without_update(tmp_path):
    docs = [
        {
            "document_id": "doc-1",
            "id": 1,
            "url": "https://example.hu/kep.png",
            "content_type": "image/png",
            "warc_file": "fluxlib-nincs.warc.gz",
            "warc_record_id": "<urn:uuid:x>",
        }
    ]
    updates = []
    summary = asyncio.run(
        run_ocr(_ocr_pool(docs, updates), archive_dir=tmp_path, ocr_engine=fake_engine)
    )
    assert summary["missing_warc"] == 1
    assert updates == []


def test_run_ocr_nothing_pending():
    summary = asyncio.run(run_ocr(_ocr_pool([], []), ocr_engine=fake_engine))
    assert summary == {
        "scanned": 0, "ocr": 0, "text_layer": 0, "empty": 0, "missing_warc": 0,
    }


# --- POST /archive/ocr/run -----------------------------------------------------

def test_ocr_run_unauthenticated_401(client):
    resp = client.post("/archive/ocr/run")
    assert resp.status_code == 401


def test_ocr_run_forbidden_without_user_manage(app, client):
    _override_user(app, {"CATALOG_WRITE"})
    resp = client.post("/archive/ocr/run")
    assert resp.status_code == 403


def test_ocr_run_empty_and_audited(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    audits = []

    def handler(query, args):
        if "FROM archive_documents" in query:
            return []
        if "INSERT INTO audit_log" in query:
            audits.append(args)
        return None

    use_pool(handler)
    resp = client.post("/archive/ocr/run")
    assert resp.status_code == 200
    assert resp.json() == {
        "scanned": 0, "ocr": 0, "text_layer": 0, "empty": 0, "missing_warc": 0,
    }
    assert audits[0][1] == "ARCHIVE_OCR_RUN"
