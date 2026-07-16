"""Tartalomkinyerés (4.2) — fő szöveg és metaadat a WARC-okból.

A kinyerés a WARC-ok fölötti **külön menet**, nem a letöltés része: a WARC az
igazságforrás, a kinyerés bármikor újrafuttatható (akár később, jobb
kinyerővel — a sorok törlése után). A ``trafilatura`` a fő szöveget adja
(navigáció, lábléc, reklám nélkül) a metaadatokkal (szerző, dátum, nyelv …)
együtt; az eredmény letöltésenként egy sor az ``archive_documents`` táblában.

Az újrafuttatás idempotens: csak a még feldolgozatlan letöltések kerülnek
sorra, és a kimenetel akkor is rögzül, ha nincs kinyerhető tartalom
(``empty``) vagy a formátum nem HTML (``unsupported``) — így nem dolgozzuk fel
őket újra. A hiányzó WARC állomány viszont csak naplózódik (sor nélkül):
helyreállítás után az érintett letöltések újra sorra kerülnek.
"""

import asyncio
import json
import logging
import re
from pathlib import Path

import trafilatura
from warcio.archiveiterator import ArchiveIterator

from archive import ARCHIVE_DIR

logger = logging.getLogger("extract")

# Kinyerésre alkalmas tartalomtípusok (a többi 'unsupported').
_HTML_TYPES = ("text/html", "application/xhtml+xml")

# A tárolt metaadatból kihagyott mezők: a szöveg külön oszlop, a raw_text és
# a comments pedig redundáns nagy szövegtörzs lenne a JSONB-ben.
_EXCLUDED_METADATA = {"text", "raw_text", "comments"}


def extract_content(html: str, url: str | None = None) -> dict | None:
    """Fő szöveg + metaadat kinyerése egy HTML-oldalból (trafilatura).

    Visszatérés: ``{"title", "text", "metadata"}`` — vagy ``None``, ha az
    oldalból nem nyerhető ki érdemi szöveg.
    """
    result = trafilatura.extract(
        html, url=url, output_format="json", with_metadata=True
    )
    if not result:
        return None
    data = json.loads(result)
    text = (data.get("text") or "").strip()
    if not text:
        return None
    metadata = {k: v for k, v in data.items() if k not in _EXCLUDED_METADATA}
    return {"title": data.get("title"), "text": text, "metadata": metadata}


def _decode(body: bytes, content_type: str | None) -> str:
    """A törzs dekódolása a Content-Type charset-je szerint (utf-8 alapból)."""
    match = re.search(r"charset=([\w.-]+)", content_type or "", re.IGNORECASE)
    charset = match.group(1) if match else "utf-8"
    try:
        return body.decode(charset, errors="replace")
    except LookupError:  # ismeretlen charset-név
        return body.decode("utf-8", errors="replace")


def read_warc_bodies(path: Path, record_ids: set[str]) -> dict[str, bytes]:
    """A kért válasz-rekordok törzse egy WARC állományból, azonosító szerint."""
    bodies: dict[str, bytes] = {}
    with open(path, "rb") as fh:
        for record in ArchiveIterator(fh):
            record_id = record.rec_headers.get_header("WARC-Record-ID")
            if record.rec_type == "response" and record_id in record_ids:
                bodies[record_id] = record.content_stream().read()
    return bodies


async def _store_document(
    pool, capture, *, status: str, title=None, text=None, metadata=None
) -> None:
    await pool.execute(
        """
        INSERT INTO archive_documents (capture_id, url, title, text, metadata, status)
        VALUES ($1, $2, $3, $4, $5::jsonb, $6)
        ON CONFLICT (capture_id) DO NOTHING
        """,
        capture["id"],
        capture["url"],
        title,
        text,
        json.dumps(metadata) if metadata is not None else None,
        status,
    )


async def run_extraction(pool, *, archive_dir: str | Path | None = None) -> dict:
    """A még feldolgozatlan sikeres letöltések kinyerése és tárolása.

    WARC állományonként egyszer olvasunk (a szükséges rekordok törzse egy
    menetben gyűlik ki), a trafilatura CPU-igényes kinyerése munkaszálon fut.

    Visszatérés: ``{"scanned", "extracted", "empty", "unsupported",
    "missing_warc"}``.
    """
    rows = await pool.fetch(
        """
        SELECT c.id, c.url, c.content_type, c.warc_file, c.warc_record_id
        FROM archive_captures c
        WHERE c.status = 'success'
          AND c.warc_record_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM archive_documents d WHERE d.capture_id = c.id
          )
        ORDER BY c.warc_file, c.id
        """
    )
    directory = Path(archive_dir or ARCHIVE_DIR)
    counts = {
        "scanned": len(rows),
        "extracted": 0,
        "empty": 0,
        "unsupported": 0,
        "missing_warc": 0,
    }

    by_file: dict[str, list] = {}
    for row in rows:
        by_file.setdefault(row["warc_file"], []).append(row)

    for warc_file, captures in by_file.items():
        html_captures = []
        for capture in captures:
            if (capture["content_type"] or "").lower().startswith(_HTML_TYPES):
                html_captures.append(capture)
            else:
                counts["unsupported"] += 1
                await _store_document(pool, capture, status="unsupported")

        if not html_captures:
            continue
        path = directory / warc_file
        if not path.exists():
            # Sor nélkül hagyjuk: az állomány helyreállítása után az érintett
            # letöltések automatikusan újra sorra kerülnek.
            counts["missing_warc"] += len(html_captures)
            logger.warning("Hiányzó WARC állomány: %s", path)
            continue
        wanted = {c["warc_record_id"] for c in html_captures}
        bodies = await asyncio.to_thread(read_warc_bodies, path, wanted)

        for capture in html_captures:
            body = bodies.get(capture["warc_record_id"])
            if body is None:
                counts["missing_warc"] += 1
                logger.warning(
                    "Hiányzó WARC-rekord: %s a(z) %s állományban",
                    capture["warc_record_id"],
                    warc_file,
                )
                continue
            html = _decode(body, capture["content_type"])
            result = await asyncio.to_thread(extract_content, html, capture["url"])
            if result is None:
                counts["empty"] += 1
                await _store_document(pool, capture, status="empty")
            else:
                counts["extracted"] += 1
                await _store_document(
                    pool,
                    capture,
                    status="extracted",
                    title=result["title"],
                    text=result["text"],
                    metadata=result["metadata"],
                )

    logger.info("Kinyerési futás kész: %s", counts)
    return counts
