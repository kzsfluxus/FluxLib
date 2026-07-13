"""RAG-chatbot (3.5) tesztjei — futó Ollama és valódi modell nélkül.

A ``FakePool`` adja a tudásbázis-találatokat, a ``FakeLLM`` a választ; itt a
*RAG-szerződést* ellenőrizzük: fedezet esetén forráshivatkozásos válasz, a
kontextus tényleg a promptba kerül, fedezet híján determinisztikus elhárítás
az LLM meghívása nélkül, és a hibafordítás (503/504).
"""

from deps import get_current_user
from embeddings import get_embedder
from llm import LLMTimeoutError, LLMUnavailableError, get_llm
from rag import (
    NO_COVERAGE_ANSWER,
    RAG_SYSTEM_PROMPT,
    build_context,
    chunk_label,
    relevant_chunks,
)

CHUNK_ID = "55555555-5555-5555-5555-555555555555"


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


class FakeLLM:
    """Determinisztikus LLM-helyettesítő: fix válasz vagy előírt hiba."""

    model = "fake-model"

    def __init__(self, response="Válasz a kontextusból. [1]", error=None):
        self._response = response
        self._error = error
        self.last_prompt = None
        self.last_system = None
        self.calls = 0

    async def generate(self, prompt, *, system=None):
        self.calls += 1
        if self._error is not None:
            raise self._error
        self.last_prompt = prompt
        self.last_system = system
        return self._response

    async def list_models(self):
        return [self.model]


class BrokenEmbedder:
    def embed(self, text: str) -> list[float]:
        raise RuntimeError("a modell nem elérhető")


def _chunk_row(content, *, score, source="gyik.md", title="GYIK", chunk_index=0):
    return {
        "id": CHUNK_ID,
        "source": source,
        "title": title,
        "chunk_index": chunk_index,
        "content": content,
        "score": score,
    }


def _setup(app, use_pool, rows, llm=None):
    """Szokásos chat-környezet: jog + tudásbázis-találatok + fake LLM."""
    _override_user(app, {"CATALOG_READ"})
    fake = llm or FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake

    def handler(query, args):
        if "FROM knowledge_chunks" in query:
            return rows
        return None

    use_pool(handler)
    return fake


# --- Tiszta RAG-segédek ----------------------------------------------------

def test_relevant_chunks_filters_below_threshold():
    rows = [_chunk_row("jó", score=0.8), _chunk_row("gyenge", score=0.1)]
    kept = relevant_chunks(rows, min_score=0.35)
    assert [r["content"] for r in kept] == ["jó"]


def test_chunk_label_with_and_without_title():
    assert chunk_label(_chunk_row("x", score=1)) == "GYIK — gyik.md"
    assert chunk_label(_chunk_row("x", score=1, title=None)) == "gyik.md"


def test_build_context_numbers_and_labels():
    rows = [
        _chunk_row("Első részlet.", score=0.9),
        _chunk_row("Második részlet.", score=0.8, source="nyitvatartas.md",
                   title="Nyitvatartás", chunk_index=2),
    ]
    context = build_context(rows)
    assert "[1] (GYIK — gyik.md)\nElső részlet." in context
    assert "[2] (Nyitvatartás — nyitvatartas.md)\nMásodik részlet." in context


# --- POST /ai/chat -----------------------------------------------------------

def test_chat_unauthenticated_401(client):
    resp = client.post("/ai/chat", json={"question": "Meddig vannak nyitva?"})
    assert resp.status_code == 401


def test_chat_grounded_answer_with_sources(app, client, use_pool):
    rows = [
        _chunk_row("Szerda: 10:00–20:00", score=0.82, source="nyitvatartas.md",
                   title="Nyitvatartás"),
        _chunk_row("A kölcsönzés 28 nap.", score=0.55),
    ]
    fake = _setup(app, use_pool, rows)

    resp = client.post("/ai/chat", json={"question": "Meddig vannak nyitva szerdán?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["grounded"] is True
    assert body["answer"] == "Válasz a kontextusból. [1]"
    # Forráshivatkozás: a promptba adott sorrendben, sorszámozva.
    assert [(s["ref"], s["source"]) for s in body["sources"]] == [
        (1, "nyitvatartas.md"), (2, "gyik.md"),
    ]
    # A kontextus és a kérdés tényleg a promptba került, a RAG-rendszerprompttal.
    assert "Szerda: 10:00–20:00" in fake.last_prompt
    assert "Meddig vannak nyitva szerdán?" in fake.last_prompt
    assert fake.last_system == RAG_SYSTEM_PROMPT


def test_chat_out_of_context_declines_without_llm(app, client, use_pool):
    # Minden találat a küszöb alatt: nincs fedezet.
    rows = [_chunk_row("Valami messzi.", score=0.12)]
    fake = _setup(app, use_pool, rows)

    resp = client.post("/ai/chat", json={"question": "Mennyi a Hold tömege?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["grounded"] is False
    assert body["answer"] == NO_COVERAGE_ANSWER
    assert body["sources"] == []
    # Az LLM-et meg sem hívtuk.
    assert fake.calls == 0


def test_chat_empty_knowledge_base_declines(app, client, use_pool):
    fake = _setup(app, use_pool, [])
    resp = client.post("/ai/chat", json={"question": "Bármi?"})
    assert resp.status_code == 200
    assert resp.json()["grounded"] is False
    assert fake.calls == 0


def test_chat_blank_question_declines(app, client, use_pool):
    fake = _setup(app, use_pool, [])
    resp = client.post("/ai/chat", json={"question": "   "})
    assert resp.status_code == 200
    assert resp.json()["answer"] == NO_COVERAGE_ANSWER
    assert fake.calls == 0


def test_chat_llm_timeout_504(app, client, use_pool):
    rows = [_chunk_row("Fedezet van.", score=0.9)]
    _setup(app, use_pool, rows, llm=FakeLLM(error=LLMTimeoutError("időtúllépés")))
    resp = client.post("/ai/chat", json={"question": "Kérdés?"})
    assert resp.status_code == 504


def test_chat_llm_unavailable_503(app, client, use_pool):
    rows = [_chunk_row("Fedezet van.", score=0.9)]
    _setup(app, use_pool, rows, llm=FakeLLM(error=LLMUnavailableError("nem fut")))
    resp = client.post("/ai/chat", json={"question": "Kérdés?"})
    assert resp.status_code == 503


def test_chat_embedder_failure_503(app, client, use_pool):
    _override_user(app, {"CATALOG_READ"})
    app.dependency_overrides[get_embedder] = lambda: BrokenEmbedder()
    use_pool(lambda query, args: None)
    resp = client.post("/ai/chat", json={"question": "Kérdés?"})
    assert resp.status_code == 503
