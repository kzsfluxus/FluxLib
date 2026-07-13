"""Helyi LLM integráció (3.3) — Ollama-kliens, prompt-sablon, hibakezelés.

A rendszer helyi nyelvi modellt használ (Ollama), külső API nélkül — a
könyvtári adatok nem hagyják el a szervert. Ez a modul a 3.5 RAG-chatbot
alapja: itt él a kapcsolat, a prompt-sablon és a hibatípusok.

**Tervezési elvek**

- A modulnak nincs FastAPI/DB függősége (mint a :mod:`security`): a hibákat
  típusos kivételként dobja (:class:`LLMTimeoutError`,
  :class:`LLMUnavailableError`), a HTTP-státuszra fordítás a router dolga.
- A kliens **determinisztikus** beállításokkal hív (``temperature=0`` + fix
  ``seed``): ugyanarra a promptra ugyanaz a válasz jön — tesztelhető és
  reprodukálható viselkedés.
- A kliens **singleton-függőség** (:func:`get_llm`), a tesztekben
  ``dependency_overrides`` egy determinisztikus fake-re cseréli — a tesztek
  nem igényelnek futó Ollamát.
- Az elérhetetlenség **várt állapot** (a modell letöltése kézi lépés):
  a hívó rétegek tisztán jelzik (503/504), sosem omlanak össze tőle.
"""

import os
from typing import Protocol

import httpx

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://ollama:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")
OLLAMA_TIMEOUT_SECONDS = float(os.environ.get("OLLAMA_TIMEOUT_SECONDS", "60"))

# Fix seed a determinisztikus válaszhoz (temperature=0 mellett).
GENERATION_SEED = 42

# A rendszer-prompt: a 3.5 RAG-chatbot alapszemélyisége. A válasz nyelve a
# kérdés nyelvét követi (a felület négynyelvű: en/hu/fr/de).
SYSTEM_PROMPT = (
    "Te a FluxLib könyvtári rendszer segítőkész asszisztense vagy. "
    "Tömören, pontosan válaszolsz, a kérdés nyelvén. "
    "Ha a kérdésre a megadott kontextus nem ad fedezetet, ezt jelzed, "
    "és nem találsz ki választ."
)


def build_prompt(question: str, context: str | None = None) -> str:
    """A felhasználói prompt összeállítása, opcionális kontextussal.

    A RAG-mintát (3.5) készíti elő: a kontextus (tudásbázis-részletek) a
    kérdés elé kerül, jelölt blokkban — kontextus nélkül a kérdés önmagában
    megy a modellnek.
    """
    if context and context.strip():
        return f"Kontextus:\n{context.strip()}\n\nKérdés: {question}"
    return question


# --- Hibatípusok ----------------------------------------------------------

class LLMError(Exception):
    """LLM-hívási hiba (közös ős)."""


class LLMTimeoutError(LLMError):
    """A modell nem válaszolt időben."""


class LLMUnavailableError(LLMError):
    """Az Ollama nem érhető el, vagy hibával válaszolt."""


# --- Kliens ---------------------------------------------------------------

class LLM(Protocol):
    """Szöveges promptra szöveges választ ad; az elérhetőségéről beszámol."""

    model: str

    async def generate(self, prompt: str, *, system: str | None = None) -> str:
        ...

    async def list_models(self) -> list[str]:
        ...


class OllamaClient:
    """Helyi Ollama-szerver kliense (determinisztikus generálás)."""

    def __init__(
        self,
        base_url: str = OLLAMA_URL,
        model: str = OLLAMA_MODEL,
        timeout: float = OLLAMA_TIMEOUT_SECONDS,
    ):
        self._base_url = base_url.rstrip("/")
        self.model = model
        self._timeout = timeout

    async def generate(self, prompt: str, *, system: str | None = None) -> str:
        """Egy prompt megválaszolása (nem streamelt, determinisztikus).

        Időtúllépésre :class:`LLMTimeoutError`, minden más kapcsolati/HTTP
        hibára :class:`LLMUnavailableError`.
        """
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0, "seed": GENERATION_SEED},
        }
        if system is not None:
            payload["system"] = system
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(f"{self._base_url}/api/generate", json=payload)
                resp.raise_for_status()
                return resp.json()["response"]
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(
                f"A(z) {self.model} modell nem válaszolt {self._timeout:g} s alatt."
            ) from exc
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise LLMUnavailableError(f"Az Ollama nem érhető el: {exc}") from exc

    async def list_models(self) -> list[str]:
        """A helyben elérhető (letöltött) modellek nevei.

        Hibára ugyanazokat a kivételeket dobja, mint a :meth:`generate`.
        """
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(f"{self._base_url}/api/tags")
                resp.raise_for_status()
                return [m["name"] for m in resp.json().get("models", [])]
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError("Az Ollama nem válaszolt időben.") from exc
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise LLMUnavailableError(f"Az Ollama nem érhető el: {exc}") from exc


_llm: LLM | None = None


def get_llm() -> LLM:
    """FastAPI-függőség: a megosztott LLM-kliens (singleton).

    A tesztekben ``dependency_overrides`` determinisztikus fake-re cseréli,
    így ott nem kell futó Ollama.
    """
    global _llm
    if _llm is None:
        _llm = OllamaClient()
    return _llm
