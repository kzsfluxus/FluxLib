"""Webarchívum (4.1) — ütemezett letöltés + szabványos WARC-mentés.

Az archiválandó URL-lista (célok) az ``archive_targets`` táblában él; egy futás
(:func:`run_archive`) az **aktív** célokat httpx-szel letölti, és egyetlen
tömörített WARC állományba írja (``warcio``: warcinfo fejrekord + válasz-
rekordok). Minden letöltés — a sikertelen is — az ``archive_captures`` táblába
naplózódik; egy hibás URL nem állítja meg a futást.

A modul a késedelmi díj (``fees.py``) mintáját követi: a logika az
alkalmazásrétegben él, az éjszakai háttérfeladat (:mod:`main` ütemező) és a
manuális ``POST /archive/run`` végpont ugyanezt futtatja. A ``transport``
paraméter tesztekhez injektálható (``httpx.MockTransport``), így hálózat
nélkül tesztelhető.
"""

import logging
import os
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import httpx
from warcio.statusandheaders import StatusAndHeaders
from warcio.warcwriter import WARCWriter

logger = logging.getLogger("archive")

# Archívum-beállítások (env-ből felülírható konstansok).
ARCHIVE_DIR = os.environ.get("ARCHIVE_DIR", "/data/archive")
FETCH_TIMEOUT_SECONDS = float(os.environ.get("ARCHIVE_FETCH_TIMEOUT_SECONDS", "30"))
USER_AGENT = os.environ.get(
    "ARCHIVE_USER_AGENT", "FluxLibArchiver/1.0 (konyvtari webarchivum)"
)

# A HTTP-átvitel technikai fejlécei: a httpx a törzset már dekódolva adja
# vissza, ezért ezek a WARC-rekordban félrevezetőek lennének (a warcio a
# tényleges rekordhosszt maga számolja).
_TRANSPORT_HEADERS = {"content-encoding", "content-length", "transfer-encoding"}


def write_response_record(writer: WARCWriter, url: str, response: httpx.Response) -> str:
    """Egy HTTP-válasz szabványos WARC ``response`` rekordként való kiírása.

    Visszatérés: a rekord ``WARC-Record-ID``-ja (a naplóban ez azonosítja a
    letöltést az állományon belül).
    """
    headers = [
        (name, value)
        for name, value in response.headers.items()
        if name.lower() not in _TRANSPORT_HEADERS
    ]
    http_headers = StatusAndHeaders(
        f"{response.status_code} {response.reason_phrase}", headers, protocol="HTTP/1.1"
    )
    record = writer.create_warc_record(
        url, "response", payload=BytesIO(response.content), http_headers=http_headers
    )
    writer.write_record(record)
    return record.rec_headers.get_header("WARC-Record-ID")


async def _log_capture(
    pool,
    *,
    target_id,
    url: str,
    status: str,
    warc_file: str,
    http_status: int | None = None,
    content_type: str | None = None,
    content_length: int | None = None,
    warc_record_id: str | None = None,
    error: str | None = None,
) -> None:
    """Egy letöltés naplósora az ``archive_captures`` táblába."""
    await pool.execute(
        """
        INSERT INTO archive_captures
            (target_id, url, status, http_status, content_type, content_length,
             warc_file, warc_record_id, error)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
        """,
        target_id,
        url,
        status,
        http_status,
        content_type,
        content_length,
        warc_file,
        warc_record_id,
        error,
    )


async def run_archive(
    pool,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    archive_dir: str | Path | None = None,
    now: datetime | None = None,
) -> dict:
    """Az aktív célok letöltése és archiválása egyetlen WARC állományba.

    Minden futás új, időbélyeges ``fluxlib-YYYYMMDD-HHMMSS.warc.gz`` állományt
    nyit (a WARC append-only természetű: a régi mentések érintetlenek maradnak,
    így a futások időbeli pillanatképek). A nem-2xx válasz is archiválódik —
    egy 404 is a webhely állapotának hiteles lenyomata —, a ``http_status``
    oszlop mondja el, mit válaszolt a szerver. Csak a hálózati/protokoll-hiba
    számít sikertelennek.

    Visszatérés: ``{"targets", "archived", "failed", "warc_file"}``.
    """
    now = now or datetime.now(timezone.utc)
    targets = await pool.fetch(
        "SELECT id, url FROM archive_targets WHERE is_active ORDER BY created_at"
    )
    if not targets:
        return {"targets": 0, "archived": 0, "failed": 0, "warc_file": None}

    directory = Path(archive_dir or ARCHIVE_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    warc_file = f"fluxlib-{now:%Y%m%d-%H%M%S}.warc.gz"

    archived = failed = 0
    async with httpx.AsyncClient(
        timeout=FETCH_TIMEOUT_SECONDS,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
        transport=transport,
    ) as client:
        with open(directory / warc_file, "wb") as fh:
            writer = WARCWriter(fh, gzip=True)
            writer.write_record(
                writer.create_warcinfo_record(
                    warc_file, {"software": "FluxLib webarchivum (httpx + warcio)"}
                )
            )
            for target in targets:
                url = target["url"]
                try:
                    response = await client.get(url)
                    # Átirányítás után a végső URL a rekord URI-ja: az a
                    # tartalom tényleges forrása.
                    record_id = write_response_record(writer, str(response.url), response)
                except httpx.HTTPError as exc:
                    failed += 1
                    error = f"{type(exc).__name__}: {exc}"
                    logger.warning("Archiválás sikertelen: %s — %s", url, error)
                    await _log_capture(
                        pool,
                        target_id=target["id"],
                        url=url,
                        status="failed",
                        warc_file=warc_file,
                        error=error,
                    )
                    continue
                archived += 1
                await _log_capture(
                    pool,
                    target_id=target["id"],
                    url=url,
                    status="success",
                    warc_file=warc_file,
                    http_status=response.status_code,
                    content_type=response.headers.get("content-type"),
                    content_length=len(response.content),
                    warc_record_id=record_id,
                )

    summary = {
        "targets": len(targets),
        "archived": archived,
        "failed": failed,
        "warc_file": warc_file,
    }
    logger.info("Archív futás kész: %s", summary)
    return summary
