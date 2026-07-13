"""Helyi LLM integráció (3.3) tesztjei — futó Ollama nélkül.

A klienst egy determinisztikus ``FakeLLM`` helyettesíti (``get_llm`` override);
itt a *szerződést* ellenőrizzük: a prompt-sablon összeállítását, a rendszer-
prompt átadását, a determinisztikus választ és a hibafordítást (504/503).
"""

from deps import get_current_user
from llm import (
    LLMTimeoutError,
    LLMUnavailableError,
    SYSTEM_PROMPT,
    build_prompt,
    get_llm,
)


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


class FakeLLM:
    """Determinisztikus LLM-helyettesítő: fix válasz vagy előírt hiba."""

    model = "fake-model"

    def __init__(self, response="Determinisztikus válasz.", models=None, error=None):
        self._response = response
        self._models = models if models is not None else ["fake-model:latest"]
        self._error = error
        self.last_prompt = None
        self.last_system = None

    async def generate(self, prompt, *, system=None):
        if self._error is not None:
            raise self._error
        self.last_prompt = prompt
        self.last_system = system
        return self._response

    async def list_models(self):
        if self._error is not None:
            raise self._error
        return self._models


def _use_llm(app, fake: FakeLLM):
    app.dependency_overrides[get_llm] = lambda: fake


# --- Prompt-sablon (tiszta függvény) --------------------------------------

def test_build_prompt_without_context_is_question():
    assert build_prompt("Meddig tart a kölcsönzés?") == "Meddig tart a kölcsönzés?"


def test_build_prompt_with_context_prepends_block():
    prompt = build_prompt("Meddig?", context="A kölcsönzés 28 nap.")
    assert prompt.startswith("Kontextus:\nA kölcsönzés 28 nap.")
    assert prompt.endswith("Kérdés: Meddig?")


def test_build_prompt_blank_context_ignored():
    assert build_prompt("Kérdés?", context="   ") == "Kérdés?"


# --- POST /ai/generate -----------------------------------------------------

def test_generate_unauthenticated_401(client):
    resp = client.post("/ai/generate", json={"prompt": "Szia"})
    assert resp.status_code == 401


def test_generate_forbidden_without_user_manage(app, client):
    _override_user(app, {"CATALOG_READ", "LOAN_MANAGE"})
    resp = client.post("/ai/generate", json={"prompt": "Szia"})
    assert resp.status_code == 403


def test_generate_returns_deterministic_response(app, client):
    _override_user(app, {"USER_MANAGE"})
    fake = FakeLLM(response="Mindig ugyanez.")
    _use_llm(app, fake)

    first = client.post("/ai/generate", json={"prompt": "Teszt-prompt"})
    second = client.post("/ai/generate", json={"prompt": "Teszt-prompt"})
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() == {
        "model": "fake-model", "response": "Mindig ugyanez.",
    }
    # A rendszer-prompt és a nyers kérdés megy a modellnek.
    assert fake.last_system == SYSTEM_PROMPT
    assert fake.last_prompt == "Teszt-prompt"


def test_generate_with_context_uses_template(app, client):
    _override_user(app, {"USER_MANAGE"})
    fake = FakeLLM()
    _use_llm(app, fake)

    resp = client.post(
        "/ai/generate",
        json={"prompt": "Meddig?", "context": "A kölcsönzés 28 nap."},
    )
    assert resp.status_code == 200
    assert fake.last_prompt == build_prompt("Meddig?", "A kölcsönzés 28 nap.")


def test_generate_timeout_504(app, client):
    _override_user(app, {"USER_MANAGE"})
    _use_llm(app, FakeLLM(error=LLMTimeoutError("A modell nem válaszolt időben.")))
    resp = client.post("/ai/generate", json={"prompt": "Szia"})
    assert resp.status_code == 504


def test_generate_unavailable_503(app, client):
    _override_user(app, {"USER_MANAGE"})
    _use_llm(app, FakeLLM(error=LLMUnavailableError("Az Ollama nem érhető el.")))
    resp = client.post("/ai/generate", json={"prompt": "Szia"})
    assert resp.status_code == 503


# --- GET /ai/health ---------------------------------------------------------

def test_ai_health_ok_with_model_tag(app, client):
    _use_llm(app, FakeLLM(models=["fake-model:latest", "egyeb:7b"]))
    resp = client.get("/ai/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["model_available"] is True
    assert body["models"] == ["fake-model:latest", "egyeb:7b"]


def test_ai_health_model_not_pulled(app, client):
    _use_llm(app, FakeLLM(models=["egyeb:7b"]))
    resp = client.get("/ai/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"          # az Ollama fut...
    assert body["model_available"] is False  # ...de a modell még nincs letöltve


def test_ai_health_unavailable_is_status_not_error(app, client):
    _use_llm(app, FakeLLM(error=LLMUnavailableError("nincs kapcsolat")))
    resp = client.get("/ai/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "unavailable"
    assert body["model_available"] is False
    assert "nincs kapcsolat" in body["detail"]
