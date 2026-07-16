"""NLP-feldolgozás (4.4) tesztjei — valódi modellek nélkül.

A motort determinisztikus ``FakeNLPEngine`` helyettesíti (a FakeEmbedder /
fake OCR-motor mintájára). A szerződés: a tartalmakhoz kulcsszó, entitás és
téma társul — a kulcsszó+entitás dokumentumonként idempotensen (``nlp_at``),
a téma korpusz-szinten (küszöb alatt kimarad, a kívülálló ``NULL``); egy
rossz dokumentum nem állítja meg a menetet, a hiányzó modell viszont 503,
átírt sor nélkül.
"""

import asyncio
import json

from conftest import FakePool
from deps import get_current_user
from nlp import NLPUnavailableError, get_nlp, run_nlp

DOC_ID = "66666666-6666-6666-6666-666666666666"


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


class FakeNLPEngine:
    """Determinisztikus annotációk; a téma a szöveg sorszámától függ."""

    def keywords(self, text):
        return [{"keyword": "kulcsszó", "score": 0.91}]

    def entities(self, text):
        return [{"text": "Budapest", "label": "LOC"}]

    def topics(self, texts):
        # Az utolsó dokumentum kívülálló (None), a többi a 0-s témába kerül.
        topic = {"id": 0, "label": "könyvtár / archívum / gyűjtemény",
                 "words": ["könyvtár", "archívum", "gyűjtemény"]}
        return [topic] * (len(texts) - 1) + [None]


class BrokenNLPEngine:
    def keywords(self, text):
        raise NLPUnavailableError("a modell nem elérhető")

    entities = keywords
    topics = keywords


def _doc(i):
    return {"id": f"doc-{i}", "text": f"A(z) {i}. dokumentum szövege."}


def _nlp_pool(pending, corpus, updates):
    def handler(query, args):
        if "nlp_at IS NULL" in query:
            return pending
        if "SELECT id, text FROM archive_documents" in query:
            return corpus
        if "UPDATE archive_documents" in query:
            updates.append(args)
        return None

    return FakePool(handler)


# --- run_nlp -------------------------------------------------------------------

def test_run_nlp_annotates_pending_documents():
    pending = [_doc(1), _doc(2)]
    updates = []
    summary = asyncio.run(
        run_nlp(_nlp_pool(pending, pending, updates), engine=FakeNLPEngine())
    )
    assert summary["scanned"] == 2
    assert summary["annotated"] == 2
    assert summary["failed"] == 0
    assert summary["topics_run"] is False    # 2 < küszöb: téma kimarad
    # Dokumentumonkénti UPDATE: id, keywords, entities (az nlp_at SQL-ben).
    assert len(updates) == 2
    doc_id, keywords, entities = updates[0]
    assert doc_id == "doc-1"
    assert json.loads(keywords) == [{"keyword": "kulcsszó", "score": 0.91}]
    assert json.loads(entities) == [{"text": "Budapest", "label": "LOC"}]


def test_run_nlp_topics_over_threshold_with_outlier():
    corpus = [_doc(i) for i in range(4)]
    updates = []
    summary = asyncio.run(
        run_nlp(
            _nlp_pool([], corpus, updates),
            engine=FakeNLPEngine(),
            topic_min_docs=3,
        )
    )
    assert summary["topics_run"] is True
    assert summary["corpus"] == 4
    assert summary["topics_assigned"] == 3   # az utolsó kívülálló
    # Kötegelt téma-UPDATE: id-lista + jsonb-lista, a kívülálló NULL.
    ids, payloads = updates[-1]
    assert ids == [f"doc-{i}" for i in range(4)]
    assert json.loads(payloads[0])["label"].startswith("könyvtár")
    assert payloads[-1] is None


def test_run_nlp_idempotent_when_nothing_pending():
    updates = []
    summary = asyncio.run(
        run_nlp(_nlp_pool([], [], updates), engine=FakeNLPEngine())
    )
    assert summary == {
        "scanned": 0, "annotated": 0, "failed": 0,
        "corpus": 0, "topics_run": False, "topics_assigned": 0,
    }
    assert updates == []


def test_run_nlp_bad_document_does_not_stop_the_run():
    class FlakyEngine(FakeNLPEngine):
        def keywords(self, text):
            if "1." in text:
                raise ValueError("feldolgozhatatlan szöveg")
            return super().keywords(text)

    pending = [_doc(1), _doc(2)]
    updates = []
    summary = asyncio.run(
        run_nlp(_nlp_pool(pending, pending, updates), engine=FlakyEngine())
    )
    # A rossz dokumentum kimarad (nlp_at nélkül — később újra próbálkozik),
    # a többi annotálódik.
    assert summary["annotated"] == 1
    assert summary["failed"] == 1
    assert [u[0] for u in updates] == ["doc-2"]


def test_run_nlp_unavailable_model_aborts_without_updates():
    pending = [_doc(1)]
    updates = []
    try:
        asyncio.run(
            run_nlp(_nlp_pool(pending, pending, updates), engine=BrokenNLPEngine())
        )
        raised = False
    except NLPUnavailableError:
        raised = True
    assert raised
    assert updates == []


# --- POST /archive/nlp/run ------------------------------------------------------

def test_nlp_run_unauthenticated_401(client):
    resp = client.post("/archive/nlp/run")
    assert resp.status_code == 401


def test_nlp_run_forbidden_without_user_manage(app, client):
    _override_user(app, {"CATALOG_WRITE"})
    resp = client.post("/archive/nlp/run")
    assert resp.status_code == 403


def test_nlp_run_empty_and_audited(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    app.dependency_overrides[get_nlp] = lambda: FakeNLPEngine()
    audits = []

    def handler(query, args):
        if "FROM archive_documents" in query:
            return []
        if "INSERT INTO audit_log" in query:
            audits.append(args)
        return None

    use_pool(handler)
    resp = client.post("/archive/nlp/run")
    assert resp.status_code == 200
    assert resp.json() == {
        "scanned": 0, "annotated": 0, "failed": 0,
        "corpus": 0, "topics_run": False, "topics_assigned": 0,
    }
    assert audits[0][1] == "ARCHIVE_NLP_RUN"


def test_nlp_run_missing_model_503(app, client, use_pool):
    _override_user(app, {"USER_MANAGE"})
    app.dependency_overrides[get_nlp] = lambda: BrokenNLPEngine()

    def handler(query, args):
        if "nlp_at IS NULL" in query:
            return [_doc(1)]
        return None

    use_pool(handler)
    resp = client.post("/archive/nlp/run")
    assert resp.status_code == 503


# --- GET /archive/documents/{id} — annotációk a válaszban ------------------------

def test_get_document_includes_annotations(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    row = {
        "id": DOC_ID,
        "capture_id": 7,
        "url": "https://example.hu/proba",
        "title": "Próba cikk",
        "status": "extracted",
        "text": "Szöveg.",
        "metadata": json.dumps({"language": "hu"}),
        "keywords": json.dumps([{"keyword": "kulcsszó", "score": 0.91}]),
        "entities": json.dumps([{"text": "Budapest", "label": "LOC"}]),
        "topic": json.dumps({"id": 0, "label": "könyvtár", "words": ["könyvtár"]}),
        "dublin_core": json.dumps({"title": ["Próba cikk"], "type": ["Text"]}),
        "text_chars": 7,
        "extracted_at": "2026-07-16 03:05:00+00",
    }
    use_pool(lambda q, a: row if "FROM archive_documents" in q else None)
    resp = client.get(f"/archive/documents/{DOC_ID}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["keywords"][0]["keyword"] == "kulcsszó"
    assert body["entities"][0]["label"] == "LOC"
    assert body["topic"]["label"] == "könyvtár"
