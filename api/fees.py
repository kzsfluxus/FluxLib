"""Késedelmi díj (1.7) — tiszta díjszámítás + kötegelt frissítés.

A díjlogika szándékosan az **alkalmazásrétegben** él (nem tárolt eljárásban),
így önállóan, adatbázis nélkül egységtesztelhető. Az éjszakai háttérfeladat
(:mod:`main` ütemező) és a manuális ``POST /loans/overdue/run`` végpont egyaránt
ezt a logikát futtatja a lejárt, vissza nem hozott kölcsönzésekre.

A díj **napi tétel × egész késedelmi napok**, türelmi idővel, és kölcsönzésenként
**maximált** összeggel. A számítás determinisztikus: ugyanarra a határidőre és
``now``-ra mindig ugyanazt adja, így ismételt futtatás idempotens.
"""

import os
from datetime import datetime, timezone
from decimal import Decimal

# Díj-házirend (alkalmazásrétegbeli, env-ből felülírható konstansok).
FEE_PER_DAY = Decimal(os.environ.get("OVERDUE_FEE_PER_DAY", "50.00"))
MAX_FEE = Decimal(os.environ.get("OVERDUE_FEE_MAX", "5000.00"))
GRACE_DAYS = int(os.environ.get("OVERDUE_FEE_GRACE_DAYS", "0"))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def days_overdue(due_date: datetime, now: datetime, grace_days: int = GRACE_DAYS) -> int:
    """Hány **egész** napja jár le a kölcsönzés, a türelmi időt levonva.

    A nap alatti késés nem számít (a teljes első nap türelmi időn felül kell
    elteljen). Nem-lejárt vagy türelmi időn belüli esetben ``0``.
    """
    elapsed = (now - due_date).days - grace_days
    return elapsed if elapsed > 0 else 0


def compute_overdue_fee(
    due_date: datetime,
    now: datetime,
    per_day: Decimal = FEE_PER_DAY,
    max_fee: Decimal = MAX_FEE,
    grace_days: int = GRACE_DAYS,
) -> Decimal:
    """Egy kölcsönzés késedelmi díja: napi tétel × késedelmi napok, maximálva."""
    overdue = days_overdue(due_date, now, grace_days)
    if overdue == 0:
        return Decimal("0.00")
    return min(per_day * overdue, max_fee)


async def apply_overdue_fees(pool, now: datetime | None = None) -> dict:
    """A lejárt, vissza nem hozott kölcsönzések díjának kiszámítása és frissítése.

    Egyetlen lekérdezés választja ki a lejárt tételeket (lásd
    ``idx_loans_overdue_scan``), a díj Pythonban számolódik, majd a változott
    sorok **egyetlen** kötegelt ``UPDATE``-ben frissülnek (``unnest``).

    Visszatérés: ``{"scanned": <átvizsgált>, "updated": <frissített>}``.
    """
    now = now or _now()
    rows = await pool.fetch(
        """
        SELECT id, due_date, overdue_fee
        FROM loans
        WHERE is_returned = FALSE AND due_date < $1
        ORDER BY due_date
        """,
        now,
    )

    ids: list = []
    fees: list[Decimal] = []
    for row in rows:
        new_fee = compute_overdue_fee(row["due_date"], now)
        if Decimal(str(row["overdue_fee"])) != new_fee:
            ids.append(row["id"])
            fees.append(new_fee)

    if ids:
        await pool.execute(
            """
            UPDATE loans AS l
            SET overdue_fee = u.fee
            FROM unnest($1::uuid[], $2::numeric[]) AS u(id, fee)
            WHERE l.id = u.id
            """,
            ids,
            fees,
        )

    return {"scanned": len(rows), "updated": len(ids)}
