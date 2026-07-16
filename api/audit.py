"""Audit-napló (1.10) — lényeges műveletek append-only naplózása.

A :func:`record_audit` egyetlen sort szúr az ``audit_log`` táblába a műveletet
végző felhasználóval, a művelet kódjával, az érintett rekorddal és szabad
``details`` JSONB-vel együtt.

A naplózás **best-effort**: ha a bejegyzés beszúrása meghiúsul, a fő művelet
attól még sikeres marad — egy könyvtáros kölcsönzése nem bukhat el azért, mert
az audit-sor írása nem sikerült. A hibát ``logging``-on jelezzük, nem dobjuk
tovább. (A *lekérdezés* — :mod:`routers.audit` — ezzel szemben szigorú.)

A művelet-kódok (``AUTH_LOGIN``, ``LOAN_CREATE`` …) itt, egy helyen élnek, hogy
a végpontok és a tesztek ugyanazt a szótárt használják.
"""

import json
import logging

logger = logging.getLogger("audit")

# --- Művelet-kódok -------------------------------------------------------
AUTH_LOGIN = "AUTH_LOGIN"

READER_CREATE = "READER_CREATE"
READER_UPDATE = "READER_UPDATE"
READER_DELETE = "READER_DELETE"

RECORD_CREATE = "RECORD_CREATE"
RECORD_UPDATE = "RECORD_UPDATE"
RECORD_DELETE = "RECORD_DELETE"
INSTANCE_CREATE = "INSTANCE_CREATE"
INSTANCE_UPDATE = "INSTANCE_UPDATE"
INSTANCE_DELETE = "INSTANCE_DELETE"

LOAN_CREATE = "LOAN_CREATE"
LOAN_RETURN = "LOAN_RETURN"
LOAN_RENEW = "LOAN_RENEW"
OVERDUE_RUN = "OVERDUE_RUN"

RESERVATION_CREATE = "RESERVATION_CREATE"
RESERVATION_CANCEL = "RESERVATION_CANCEL"

PREFERENCE_REBUILD = "PREFERENCE_REBUILD"

KNOWLEDGE_INGEST = "KNOWLEDGE_INGEST"
KNOWLEDGE_DELETE = "KNOWLEDGE_DELETE"

MARC_IMPORT = "MARC_IMPORT"

ARCHIVE_TARGET_CREATE = "ARCHIVE_TARGET_CREATE"
ARCHIVE_TARGET_UPDATE = "ARCHIVE_TARGET_UPDATE"
ARCHIVE_TARGET_DELETE = "ARCHIVE_TARGET_DELETE"
ARCHIVE_RUN = "ARCHIVE_RUN"
ARCHIVE_EXTRACT_RUN = "ARCHIVE_EXTRACT_RUN"
ARCHIVE_OCR_RUN = "ARCHIVE_OCR_RUN"
ARCHIVE_NLP_RUN = "ARCHIVE_NLP_RUN"
ARCHIVE_INDEX_RUN = "ARCHIVE_INDEX_RUN"

# Entitás-típusok (entity_type).
ENTITY_USER = "user"
ENTITY_READER = "reader"
ENTITY_RECORD = "bibliographic_record"
ENTITY_INSTANCE = "book_instance"
ENTITY_LOAN = "loan"
ENTITY_RESERVATION = "reservation"
ENTITY_KNOWLEDGE = "knowledge_document"
ENTITY_ARCHIVE_TARGET = "archive_target"


_INSERT_SQL = """
INSERT INTO audit_log (actor_user_id, action, entity_type, entity_id, details)
VALUES ($1::uuid, $2, $3, $4::uuid, $5::jsonb)
"""


async def record_audit(
    pool,
    *,
    actor_user_id=None,
    action: str,
    entity_type: str | None = None,
    entity_id=None,
    details: dict | None = None,
) -> None:
    """Egy audit-bejegyzés rögzítése (best-effort).

    A hibák nem terjednek tovább: ha a beszúrás elszáll, csak naplózzuk, és a
    hívó művelet zavartalanul folytatódik.
    """
    try:
        await pool.execute(
            _INSERT_SQL,
            str(actor_user_id) if actor_user_id is not None else None,
            action,
            entity_type,
            str(entity_id) if entity_id is not None else None,
            json.dumps(details) if details is not None else None,
        )
    except Exception:  # noqa: BLE001 — a naplózás sosem bukhat fel a fő műveletre
        logger.warning(
            "Audit-bejegyzés sikertelen: action=%s entity=%s/%s",
            action,
            entity_type,
            entity_id,
            exc_info=True,
        )
