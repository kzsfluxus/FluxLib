"""RAG-chatbot végpont (3.5) — ``POST /ai/chat``.

Kérdés-embedding → releváns tudásbázis-darabok (3.4) → helyi LLM válasz
(3.3) → forráshivatkozás. Ha a tudásbázisban nincs fedezet a kérdésre, a
chatbot fix válasszal hárít, az LLM meghívása nélkül (lásd :mod:`rag`).

Jogosultság: ``CATALOG_READ`` (olvasói irány, mint a tudásbázis-keresés).
Hibafordítás a 3.3 mintájára: embedding-modell hiánya → 503, LLM-időtúllépés
→ 504, elérhetetlen Ollama → 503.
"""

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from db import get_pool
from deps import require_permission
from embeddings import Embedder, get_embedder
from knowledge import search_chunks
from llm import LLM, LLMTimeoutError, LLMUnavailableError, build_prompt, get_llm
from rag import (
    NO_COVERAGE_ANSWER,
    RAG_SYSTEM_PROMPT,
    RAG_TOP_K,
    build_context,
    relevant_chunks,
)
from routers.catalog import _query_vector

router = APIRouter(prefix="/ai", tags=["ai"])


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class ChatSource(BaseModel):
    """Egy felhasznált tudásbázis-részlet hivatkozása.

    A ``ref`` a válaszbeli szögletes zárójeles szám ([1], [2], …).
    """

    ref: int
    source: str
    title: str | None
    chunk_index: int
    score: float


class ChatResponse(BaseModel):
    answer: str
    sources: list[ChatSource]
    grounded: bool  # volt-e fedezet a tudásbázisban


@router.post(
    "/chat",
    response_model=ChatResponse,
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def chat(
    data: ChatRequest,
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
    llm: LLM = Depends(get_llm),
):
    """A könyvtári tudásbázisra alapozó chatbot, forráshivatkozással.

    A válasz ``sources`` listája a promptba adott részletek sorrendjét követi,
    így a válaszbeli [n] hivatkozások visszakereshetők. Fedezet nélküli
    kérdésre determinisztikus elhárítás jön (``grounded: false``), az LLM
    meghívása nélkül.
    """
    question = data.question.strip()
    if not question:
        return ChatResponse(answer=NO_COVERAGE_ANSWER, sources=[], grounded=False)

    qvec = await _query_vector(embedder, question)  # modell-hiba → 503
    rows = await search_chunks(pool, qvec, RAG_TOP_K)
    chunks = relevant_chunks(rows)
    if not chunks:
        # Nincs fedezet: fix elhárítás, LLM-hívás nélkül.
        return ChatResponse(answer=NO_COVERAGE_ANSWER, sources=[], grounded=False)

    try:
        answer = await llm.generate(
            build_prompt(question, build_context(chunks)),
            system=RAG_SYSTEM_PROMPT,
        )
    except LLMTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)
        )
    except LLMUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        )

    return ChatResponse(
        answer=answer,
        sources=[
            ChatSource(
                ref=i,
                source=row["source"],
                title=row["title"],
                chunk_index=row["chunk_index"],
                score=float(row["score"]),
            )
            for i, row in enumerate(chunks, start=1)
        ],
        grounded=True,
    )
