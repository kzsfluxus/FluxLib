"""Olvasói preferencia-embedding (3.1) — előzményekből aggregált vektor.

Az olvasó ízlését egyetlen, stabil ``vector(384)`` írja le (``readers.
preference_embedding``): a kölcsönzött / előjegyzett címek rekord-embeddingjeinek
(2.3) **súlyozott átlaga**, egységvektorrá normalizálva. A súly két tényezőből
áll:

- **eseménytípus**: a kölcsönzés erősebb jelzés (1.0), az előjegyzés gyengébb
  (``RESERVATION_WEIGHT`` = 0.5);
- **időbeli lecsengés**: exponenciális felezés (``PREFERENCE_HALF_LIFE_DAYS``,
  alapértelmezetten 180 nap) — a friss érdeklődés számít inkább, de a régi sem
  tűnik el hirtelen. Ettől *stabil* a vektor: egy-egy új kölcsönzés finoman
  tolja, nem borítja fel.

**Tervezési elvek** (a 2.3 embedding-mintát követve)

- Az aggregálás tiszta, DB nélkül tesztelhető függvényekben él
  (:func:`recency_weight`, :func:`aggregate_preference`).
- A frissítés **best-effort**: kölcsönzéskor / előjegyzéskor hívjuk, és hiba
  esetén csak naplózunk — a fő művelet sosem bukhat el a preferencia-vektor
  miatt. A kimaradt frissítést a rebuild-végpontok pótolják.
- A vektor normalizált (egységhosszú), így a 3.2 ajánló közvetlenül koszinusz-
  hasonlósággal keresheti hozzá a legközelebbi címeket (pgvector ``<=>``).
"""

import logging
import os
from datetime import datetime, timezone

from embeddings import parse_vector, to_vector_literal

logger = logging.getLogger("preferences")

# Időbeli lecsengés fél-élete napokban: ennyi idő alatt feleződik egy esemény súlya.
HALF_LIFE_DAYS = float(os.environ.get("PREFERENCE_HALF_LIFE_DAYS", "180"))

# Az előjegyzés gyengébb preferencia-jelzés, mint a tényleges kölcsönzés.
RESERVATION_WEIGHT = 0.5

# Az olvasó előzményei a hozzájuk tartozó rekord-embeddinggel. A lemondott
# előjegyzés nem preferencia-jelzés, kihagyjuk; a vektor szövegként jön
# (asyncpg típuskodek nélkül), a parse_vector olvassa vissza.
_HISTORY_SQL = """
SELECT br.embedding::text AS embedding, l.loan_date AS event_time,
       1.0 AS base_weight
FROM loans l
JOIN book_instances bi ON bi.id = l.book_instance_id
JOIN bibliographic_records br ON br.id = bi.bibliographic_record_id
WHERE l.reader_id = $1 AND br.embedding IS NOT NULL
UNION ALL
SELECT br.embedding::text, r.reserved_at, 0.5
FROM reservations r
JOIN bibliographic_records br ON br.id = r.bibliographic_record_id
WHERE r.reader_id = $1 AND r.status <> 'cancelled'
  AND br.embedding IS NOT NULL
"""


# --- Tiszta aggregációs logika (DB nélkül tesztelhető) --------------------

def recency_weight(
    event_time: datetime, now: datetime, half_life_days: float = HALF_LIFE_DAYS
) -> float:
    """Exponenciális időbeli lecsengés: fél-életenként feleződő súly [0..1]."""
    age_days = max((now - event_time).total_seconds() / 86400.0, 0.0)
    return 0.5 ** (age_days / half_life_days)


def aggregate_preference(items) -> list[float] | None:
    """(vektor, súly) párok → normalizált preferencia-vektor.

    A vektorok súlyozott összegét egységhosszúra normalizáljuk (az átlagolás
    és az összegzés normalizálás után ugyanoda vezet). Ha nincs értékelhető
    elem, vagy a súlyok/vektorok kioltják egymást, ``None``.
    """
    total: list[float] | None = None
    for vec, weight in items:
        if weight <= 0:
            continue
        if total is None:
            total = [0.0] * len(vec)
        for i, x in enumerate(vec):
            total[i] += weight * float(x)
    if total is None:
        return None
    norm = sum(x * x for x in total) ** 0.5
    if norm == 0:
        return None
    return [x / norm for x in total]


# --- DB-frissítés (best-effort) -------------------------------------------

async def update_reader_preference(pool, reader_id, *, now: datetime | None = None) -> dict:
    """Az olvasó preferencia-vektorának újraszámítása és mentése (best-effort).

    Visszatér: ``{"events", "updated"}`` — hány előzmény-esemény volt, és
    történt-e mentés. Hiba esetén csak naplóz, nem dob — a hívó művelet
    (kölcsönzés, előjegyzés) nem bukhat el a preferencia-vektor miatt.
    """
    try:
        rows = await pool.fetch(_HISTORY_SQL, reader_id)
        now = now or datetime.now(timezone.utc)
        vec = aggregate_preference(
            (
                parse_vector(r["embedding"]),
                float(r["base_weight"]) * recency_weight(r["event_time"], now),
            )
            for r in rows
        )
        if vec is None:
            return {"events": len(rows), "updated": False}
        await pool.execute(
            """
            UPDATE readers
            SET preference_embedding = $1::vector, preference_updated_at = now()
            WHERE id = $2
            """,
            to_vector_literal(vec),
            reader_id,
        )
        return {"events": len(rows), "updated": True}
    except Exception:  # noqa: BLE001 — a preferencia sosem buktatja a fő műveletet
        logger.warning("Preferencia-frissítés sikertelen: reader=%s", reader_id, exc_info=True)
        return {"events": 0, "updated": False}


async def rebuild_all(pool) -> dict:
    """Minden előzménnyel rendelkező olvasó preferencia-vektorának újraszámítása.

    Visszatér: ``{"processed", "updated"}`` darabszámok.
    """
    rows = await pool.fetch(
        """
        SELECT DISTINCT reader_id AS id FROM loans
        UNION
        SELECT DISTINCT reader_id FROM reservations WHERE status <> 'cancelled'
        """
    )
    updated = 0
    for r in rows:
        result = await update_reader_preference(pool, r["id"])
        updated += int(result["updated"])
    return {"processed": len(rows), "updated": updated}
