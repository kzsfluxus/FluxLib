"""OCR (4.3) — szkennelt anyagok és PDF-ek szövegesítése Tesseracttal.

A 4.2 a nem-HTML letöltéseket ``unsupported`` státusszal hagyja; ez a menet a
képi (``image/*``) és PDF tartalmakat veszi elő közülük, és **kereshető
szöveggé** alakítja őket:

- **PDF**: oldalanként dől el — ha az oldalnak van beágyazott szövegrétege,
  azt vesszük át közvetlenül (nincs OCR); ha nincs (szkennelt oldal), az oldal
  képpé renderelődik (PyMuPDF) és Tesseract olvassa ki (``lang='hun'``). Így a
  vegyes (részben szkennelt) PDF is jól jár.
- **Kép**: közvetlen Tesseract-felismerés.

A kimenetel a 4.2 mintájára a soron rögzül: ``extracted`` (csak szövegréteg,
OCR nem kellett), ``ocr`` (legalább egy oldal/kép Tesseracttal), ``empty``
(nem nyerhető ki szöveg — a hibás/olvashatatlan állomány is ide kerül, a
metaadatban rögzített hibával), így az újrafuttatás idempotens. A Tesseract
*hiánya* viszont :class:`OCRUnavailableError` (router → 503): ilyenkor semmi
sem íródik át, a sorok később újra sorra kerülnek.

A ``pytesseract``/``PIL``/``fitz`` importok lazák (az ``embeddings.py``
mintájára): a modul — és a tesztelés fake motorral — a binárisok nélkül is
működik.
"""

import asyncio
import json
import logging
import os
from pathlib import Path

from archive import ARCHIVE_DIR
from extract import read_warc_bodies

logger = logging.getLogger("ocr")

# OCR-beállítások (env-ből felülírható konstansok). A nyelv a Tesseract
# formátumában több is lehet ('hun+eng').
OCR_LANGS = os.environ.get("OCR_LANGS", "hun")
PDF_MAX_PAGES = int(os.environ.get("OCR_PDF_MAX_PAGES", "25"))
RENDER_DPI = 200  # szkennelt oldal renderelési felbontása OCR-hez

# OCR-re alkalmas tartalomtípusok SQL-mintái (a 4.2 'unsupported' sorai közül).
_OCR_CONTENT_TYPES = ("image/%", "application/pdf%")


class OCRUnavailableError(RuntimeError):
    """A Tesseract (vagy a képfeldolgozó függőség) nem elérhető."""


def image_to_text(data: bytes, langs: str = OCR_LANGS) -> str:
    """Egy kép szöveggé alakítása Tesseracttal.

    A hiányzó motor :class:`OCRUnavailableError`; a hibás képadat a hívóra
    tartozik (ValueError/OSError).
    """
    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:  # hiányzó Python-függőség
        raise OCRUnavailableError(str(exc)) from exc
    from io import BytesIO

    try:
        with Image.open(BytesIO(data)) as image:
            return pytesseract.image_to_string(image, lang=langs)
    except pytesseract.TesseractNotFoundError as exc:
        raise OCRUnavailableError(str(exc)) from exc


def pdf_to_text(data: bytes, ocr_engine, *, max_pages: int = PDF_MAX_PAGES) -> dict:
    """Egy PDF szövegesítése: szövegréteg átvéve, szkennelt oldal OCR-rel.

    Visszatérés: ``{"text", "title", "pages", "ocr_pages"}`` — az ``ocr_pages``
    a ténylegesen Tesseracttal olvasott oldalak száma (0 = csak szövegréteg).
    """
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise OCRUnavailableError(str(exc)) from exc

    parts: list[str] = []
    ocr_pages = 0
    with fitz.open(stream=data, filetype="pdf") as doc:
        title = (doc.metadata.get("title") or "").strip() or None
        pages = doc.page_count
        for page in doc.pages(0, min(pages, max_pages)):
            text = page.get_text().strip()
            if not text:
                png = page.get_pixmap(dpi=RENDER_DPI).tobytes("png")
                text = ocr_engine(png).strip()
                ocr_pages += 1
            if text:
                parts.append(text)
    return {
        "text": "\n\n".join(parts),
        "title": title,
        "pages": pages,
        "ocr_pages": ocr_pages,
    }


async def _update_document(
    pool, doc_id, *, status: str, title=None, text=None, metadata=None
) -> None:
    await pool.execute(
        """
        UPDATE archive_documents
        SET status = $2, title = coalesce($3, title), text = $4,
            metadata = $5::jsonb, extracted_at = now()
        WHERE id = $1
        """,
        doc_id,
        status,
        title,
        text,
        json.dumps(metadata) if metadata is not None else None,
    )


async def run_ocr(pool, *, archive_dir: str | Path | None = None, ocr_engine=None) -> dict:
    """A képi/PDF ``unsupported`` dokumentumok szövegesítése és frissítése.

    A feldolgozás a 4.2 kinyeréssel azonos mintát követ: WARC állományonként
    egy olvasás, a CPU-igényes OCR munkaszálon. Az ``ocr_engine`` tesztekhez
    injektálható (alapból :func:`image_to_text`).

    Visszatérés: ``{"scanned", "ocr", "text_layer", "empty", "missing_warc"}``.
    """
    engine = ocr_engine or image_to_text
    rows = await pool.fetch(
        """
        SELECT d.id AS document_id, c.id, c.url, c.content_type,
               c.warc_file, c.warc_record_id
        FROM archive_documents d
        JOIN archive_captures c ON c.id = d.capture_id
        WHERE d.status = 'unsupported'
          AND (c.content_type LIKE $1 OR c.content_type LIKE $2)
        ORDER BY c.warc_file, c.id
        """,
        *_OCR_CONTENT_TYPES,
    )
    directory = Path(archive_dir or ARCHIVE_DIR)
    counts = {
        "scanned": len(rows),
        "ocr": 0,
        "text_layer": 0,
        "empty": 0,
        "missing_warc": 0,
    }

    by_file: dict[str, list] = {}
    for row in rows:
        by_file.setdefault(row["warc_file"], []).append(row)

    for warc_file, docs in by_file.items():
        path = directory / warc_file
        if not path.exists():
            counts["missing_warc"] += len(docs)
            logger.warning("Hiányzó WARC állomány: %s", path)
            continue
        wanted = {d["warc_record_id"] for d in docs}
        bodies = await asyncio.to_thread(read_warc_bodies, path, wanted)

        for doc in docs:
            body = bodies.get(doc["warc_record_id"])
            if body is None:
                counts["missing_warc"] += 1
                logger.warning(
                    "Hiányzó WARC-rekord: %s a(z) %s állományban",
                    doc["warc_record_id"],
                    warc_file,
                )
                continue
            content_type = (doc["content_type"] or "").lower()
            metadata = {"ocr_langs": OCR_LANGS, "content_type": doc["content_type"]}
            try:
                if content_type.startswith("application/pdf"):
                    result = await asyncio.to_thread(pdf_to_text, body, engine)
                    text, title = result["text"], result["title"]
                    metadata.update(pages=result["pages"], ocr_pages=result["ocr_pages"])
                    ocr_used = result["ocr_pages"] > 0
                else:
                    text = (await asyncio.to_thread(engine, body)).strip()
                    title, ocr_used = None, True
            except OCRUnavailableError:
                raise  # konfigurációs hiba: semmit sem írunk át, a hívó jelzi
            except Exception as exc:  # noqa: BLE001 — hibás/olvashatatlan állomány
                logger.warning("OCR sikertelen: %s — %s", doc["url"], exc)
                counts["empty"] += 1
                metadata["error"] = f"{type(exc).__name__}: {exc}"
                await _update_document(
                    pool, doc["document_id"], status="empty", metadata=metadata
                )
                continue

            if not text:
                counts["empty"] += 1
                await _update_document(
                    pool, doc["document_id"], status="empty", metadata=metadata
                )
            elif ocr_used:
                counts["ocr"] += 1
                await _update_document(
                    pool, doc["document_id"], status="ocr",
                    title=title, text=text, metadata=metadata,
                )
            else:
                counts["text_layer"] += 1
                await _update_document(
                    pool, doc["document_id"], status="extracted",
                    title=title, text=text, metadata=metadata,
                )

    logger.info("OCR-futás kész: %s", counts)
    return counts
