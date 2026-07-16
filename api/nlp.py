"""NLP-feldolgozás (4.4) — kulcsszó, entitás és téma a kinyert szövegekhez.

Három annotáció társul az archívum dokumentumaihoz (``archive_documents``):

- **Súlyozott kulcsszavak** (KeyBERT): a 2.3-as többnyelvű
  sentence-transformers modellel, ``[{"keyword", "score"}, …]``.
- **Névelemek** (spaCy / huspacy magyar modell): ``[{"text", "label"}, …]``.
- **Téma** (BERTopic): ``{"id", "label", "words"}`` — a kívülálló dokumentum
  témája ``NULL``.

A kulcsszó+entitás **dokumentumonkénti, idempotens** menet (az ``nlp_at``
jelzi a feldolgozottságot). A téma ezzel szemben **korpusz-szintű**: a
témamodell minden futáskor a teljes szövegállományon illeszkedik újra, és az
összes dokumentum ``topic`` mezőjét frissíti — a témák a korpusszal együtt
változnak, ezért nem dokumentumonként rögzülnek. Kis korpuszon (a
``NLP_TOPIC_MIN_DOCS`` küszöb alatt) a témamodellezés kimarad: néhány
dokumentumból nem áll elő értelmes téma.

A modellbetöltések lazák (az ``embeddings.py`` mintájára), a motor a
``get_nlp`` singleton-függőségen át érkezik (tesztben fake-re cserélhető).
A hiányzó modell/függőség :class:`NLPUnavailableError` (router → 503):
ilyenkor semmi sem íródik át. Az egyes dokumentumok feldolgozási hibája
viszont csak naplózódik — a dokumentum ``nlp_at`` nélkül marad, a következő
futás újra megpróbálja.
"""

import asyncio
import json
import logging
import os
from typing import Protocol

from embeddings import MODEL_NAME

logger = logging.getLogger("nlp")

# NLP-beállítások (env-ből felülírható konstansok).
KEYWORDS_TOP_K = int(os.environ.get("NLP_KEYWORDS_TOP_K", "8"))
SPACY_MODEL = os.environ.get("NLP_SPACY_MODEL", "hu_core_news_md")
TOPIC_MIN_DOCS = int(os.environ.get("NLP_TOPIC_MIN_DOCS", "10"))
# A modelleknek átadott szöveg hossz-korlátja: a nagyon hosszú dokumentum
# eleje hordozza a témát, a feldolgozás ideje viszont korlátos marad.
MAX_TEXT_CHARS = int(os.environ.get("NLP_MAX_TEXT_CHARS", "20000"))


class NLPUnavailableError(RuntimeError):
    """Az NLP-modell vagy függőség nem elérhető."""


class NLPEngine(Protocol):
    """Kulcsszó-, entitás- és témaannotáció szövegek fölött."""

    def keywords(self, text: str) -> list[dict]: ...

    def entities(self, text: str) -> list[dict]: ...

    def topics(self, texts: list[str]) -> list[dict | None]: ...


class HungarianNLPEngine:
    """KeyBERT + huspacy + BERTopic, lustán betöltve.

    A KeyBERT és a BERTopic a 2.3-as embedding-modellt (``EMBEDDING_MODEL``)
    használja — többnyelvű, a magyar szöveget is jól kezeli. A spaCy-modell
    (``NLP_SPACY_MODEL``) az API-image része (Dockerfile).
    """

    def __init__(self):
        self._keybert = None
        self._spacy = None

    def _load_keybert(self):
        if self._keybert is None:
            try:
                from keybert import KeyBERT  # lusta import
            except ImportError as exc:
                raise NLPUnavailableError(str(exc)) from exc
            logger.info("KeyBERT betöltése: %s", MODEL_NAME)
            self._keybert = KeyBERT(model=MODEL_NAME)
        return self._keybert

    def _load_spacy(self):
        if self._spacy is None:
            try:
                import spacy  # lusta import

                logger.info("spaCy-modell betöltése: %s", SPACY_MODEL)
                self._spacy = spacy.load(SPACY_MODEL)
            except ImportError as exc:
                raise NLPUnavailableError(str(exc)) from exc
            except OSError as exc:  # a modell nincs telepítve
                raise NLPUnavailableError(str(exc)) from exc
        return self._spacy

    def keywords(self, text: str) -> list[dict]:
        model = self._load_keybert()
        pairs = model.extract_keywords(
            text, keyphrase_ngram_range=(1, 2), top_n=KEYWORDS_TOP_K
        )
        return [
            {"keyword": keyword, "score": round(float(score), 4)}
            for keyword, score in pairs
        ]

    def entities(self, text: str) -> list[dict]:
        doc = self._load_spacy()(text)
        seen = set()
        result = []
        for ent in doc.ents:
            key = (ent.text, ent.label_)
            if key not in seen:
                seen.add(key)
                result.append({"text": ent.text, "label": ent.label_})
        return result

    def topics(self, texts: list[str]) -> list[dict | None]:
        try:
            from bertopic import BERTopic  # lusta import
            from umap import UMAP
        except ImportError as exc:
            raise NLPUnavailableError(str(exc)) from exc

        # Kis korpuszhoz igazított, determinisztikus (fix seed) beállítások —
        # az alapértelmezett UMAP/HDBSCAN paraméterek nagy korpuszra valók.
        n = len(texts)
        umap_model = UMAP(
            n_neighbors=min(15, max(2, n - 1)),
            n_components=min(5, max(2, n - 2)),
            min_dist=0.0,
            metric="cosine",
            random_state=42,
        )
        topic_model = BERTopic(
            embedding_model=MODEL_NAME,
            umap_model=umap_model,
            min_topic_size=max(2, min(10, n // 5)),
            verbose=False,
        )
        assignments, _ = topic_model.fit_transform(texts)

        result: list[dict | None] = []
        for topic_id in assignments:
            if topic_id == -1:  # kívülálló: nem tartozik témához
                result.append(None)
                continue
            words = [word for word, _ in topic_model.get_topic(topic_id)[:5]]
            result.append(
                {
                    "id": int(topic_id),
                    "label": " / ".join(words[:3]),
                    "words": words,
                }
            )
        return result


_engine: NLPEngine | None = None


def get_nlp() -> NLPEngine:
    """FastAPI-függőség: a megosztott NLP-motor (singleton).

    A tesztekben ``dependency_overrides`` egy determinisztikus fake-re cseréli,
    így ott nem töltődnek be a valódi modellek.
    """
    global _engine
    if _engine is None:
        _engine = HungarianNLPEngine()
    return _engine


async def run_nlp(
    pool,
    *,
    engine: NLPEngine | None = None,
    topic_min_docs: int = TOPIC_MIN_DOCS,
) -> dict:
    """A még annotálatlan dokumentumok kulcsszavazása + a korpusz témázása.

    1. **Dokumentumonként** (``nlp_at IS NULL``): kulcsszavak + entitások —
       a CPU-igényes hívások munkaszálon futnak; egy dokumentum hibája csak
       naplózódik, a többi feldolgozása folytatódik.
    2. **Korpusz-szinten**: ha legalább ``topic_min_docs`` szöveg van, a
       BERTopic a teljes állományon illeszkedik, és minden dokumentum
       ``topic`` mezője frissül (kötegelt UPDATE, a díjfrissítés mintájára).

    Visszatérés: ``{"scanned", "annotated", "failed", "corpus",
    "topics_run", "topics_assigned"}``.
    """
    engine = engine or get_nlp()
    pending = await pool.fetch(
        """
        SELECT id, text FROM archive_documents
        WHERE status IN ('extracted', 'ocr') AND text IS NOT NULL
          AND nlp_at IS NULL
        ORDER BY extracted_at
        """
    )
    annotated = failed = 0
    for row in pending:
        text = row["text"][:MAX_TEXT_CHARS]
        try:
            keywords = await asyncio.to_thread(engine.keywords, text)
            entities = await asyncio.to_thread(engine.entities, text)
        except NLPUnavailableError:
            raise  # konfigurációs hiba: a hívó jelzi, semmi sem íródik át
        except Exception:  # noqa: BLE001 — egy rossz dokumentum nem állítja meg a menetet
            failed += 1
            logger.warning("NLP-annotálás sikertelen: %s", row["id"], exc_info=True)
            continue
        annotated += 1
        await pool.execute(
            """
            UPDATE archive_documents
            SET keywords = $2::jsonb, entities = $3::jsonb, nlp_at = now()
            WHERE id = $1
            """,
            row["id"],
            json.dumps(keywords),
            json.dumps(entities),
        )

    corpus = await pool.fetch(
        """
        SELECT id, text FROM archive_documents
        WHERE status IN ('extracted', 'ocr') AND text IS NOT NULL
        ORDER BY extracted_at
        """
    )
    topics_run = len(corpus) >= topic_min_docs
    topics_assigned = 0
    if topics_run:
        texts = [row["text"][:MAX_TEXT_CHARS] for row in corpus]
        assignments = await asyncio.to_thread(engine.topics, texts)
        ids = [row["id"] for row in corpus]
        payloads = [
            json.dumps(topic) if topic is not None else None
            for topic in assignments
        ]
        topics_assigned = sum(1 for topic in assignments if topic is not None)
        await pool.execute(
            """
            UPDATE archive_documents AS d
            SET topic = u.topic::jsonb
            FROM unnest($1::uuid[], $2::text[]) AS u(id, topic)
            WHERE d.id = u.id
            """,
            ids,
            payloads,
        )

    summary = {
        "scanned": len(pending),
        "annotated": annotated,
        "failed": failed,
        "corpus": len(corpus),
        "topics_run": topics_run,
        "topics_assigned": topics_assigned,
    }
    logger.info("NLP-futás kész: %s", summary)
    return summary
