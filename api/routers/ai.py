"""AI-végpontok (3.3) — helyi LLM próbája és állapota.

- ``POST /ai/generate`` — teszt-prompt a helyi modellnek (determinisztikus
  válasz, ``USER_MANAGE`` joghoz kötve: infrastruktúra-próba, nem olvasói
  szolgáltatás — az olvasói chat a 3.5 RAG-chatbot lesz).
- ``GET /ai/health`` — az Ollama elérhetősége és a letöltött modellek
  (hitelesítés nélkül, mint a ``/health``-végpontok).

Hibafordítás: időtúllépés → **504**, elérhetetlen Ollama → **503** — az LLM
hiánya várt állapot, tisztán jelezzük, sosem 500.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from deps import require_permission
from llm import (
    LLM,
    LLMTimeoutError,
    LLMUnavailableError,
    SYSTEM_PROMPT,
    build_prompt,
    get_llm,
)

router = APIRouter(prefix="/ai", tags=["ai"])


class GenerateRequest(BaseModel):
    prompt: str = Field(min_length=1)
    context: str | None = Field(
        default=None, description="Opcionális kontextus a prompt elé (RAG-minta)"
    )


class GenerateResponse(BaseModel):
    model: str
    response: str


class AIHealthResponse(BaseModel):
    """Az LLM-infrastruktúra állapota; az elérhetetlenség is szabályos válasz."""

    status: str  # ok | unavailable
    model: str
    model_available: bool
    models: list[str]
    detail: str | None = None


@router.post("/generate", response_model=GenerateResponse)
async def generate(
    data: GenerateRequest,
    user: dict = Depends(require_permission("USER_MANAGE")),
    llm: LLM = Depends(get_llm),
):
    """Teszt-prompt a helyi modellnek (temperature=0 + fix seed → ugyanarra a
    promptra ugyanaz a válasz jön)."""
    try:
        text = await llm.generate(
            build_prompt(data.prompt, data.context), system=SYSTEM_PROMPT
        )
    except LLMTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)
        )
    except LLMUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        )
    return GenerateResponse(model=llm.model, response=text)


@router.get("/health", response_model=AIHealthResponse)
async def ai_health(llm: LLM = Depends(get_llm)):
    """Az Ollama elérhetősége és a letöltött modellek.

    Az elérhetetlenség itt nem hiba, hanem állapot (a modell letöltése kézi
    lépés): a válasz ``status: unavailable``-lel írja le, 200-zal.
    """
    try:
        models = await llm.list_models()
    except (LLMTimeoutError, LLMUnavailableError) as exc:
        return AIHealthResponse(
            status="unavailable",
            model=llm.model,
            model_available=False,
            models=[],
            detail=str(exc),
        )
    return AIHealthResponse(
        status="ok",
        model=llm.model,
        # Az Ollama tag-gel adja vissza a nevet (pl. "llama3.2:latest").
        model_available=any(
            m == llm.model or m.startswith(f"{llm.model}:") for m in models
        ),
        models=models,
    )
