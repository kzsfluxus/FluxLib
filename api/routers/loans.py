"""Kölcsönzési modul (1.6) — kölcsönzés, visszavétel, hosszabbítás.

Üzleti szabályok:

- **Kölcsönzéskor** a példánynak ``available`` állapotúnak kell lennie; az olvasó
  tagsága ``active``; **kiskorú** olvasóhoz **kezes** kell (a szabály a
  :mod:`routers.readers` ``is_minor`` logikáját használja újra). Sikeres
  kölcsönzéskor a példány ``on_loan`` lesz — atomikusan, egyetlen
  data-modifying CTE-ben a kölcsönzés-rekorddal együtt.
- **Visszavételkor** a kölcsönzés lezárul (``is_returned``, ``return_date``),
  a példány pedig ``available`` lesz — szintén atomikusan.
- **Hosszabbításkor** a határidő kitolódik, a ``renewed_count`` nő; a maximált
  hosszabbításszám felett, illetve ha a címre váró előjegyzés van, elutasítjuk.

A díj- és határidő-logika az alkalmazásrétegben, tiszta, tesztelhető
függvényekben él (lásd :func:`compute_due_date`, :func:`renew_due_date`).
"""

from datetime import datetime, timedelta, timezone
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from audit import (
    ENTITY_LOAN,
    LOAN_CREATE,
    LOAN_RENEW,
    LOAN_RETURN,
    OVERDUE_RUN,
    record_audit,
)
from db import get_pool
from deps import require_permission
from fees import apply_overdue_fees
from preferences import update_reader_preference
from routers.readers import is_minor

router = APIRouter(prefix="/loans", tags=["loans"])

# Kölcsönzési házirend (alkalmazásrétegbeli konstansok).
LOAN_PERIOD_DAYS = 28
RENEWAL_PERIOD_DAYS = 28
MAX_RENEWALS = 3

_LOAN_COLUMNS = (
    "id, book_instance_id, reader_id, branch_id, loan_date, due_date, "
    "return_date, renewed_count, overdue_fee, fee_paid, is_returned"
)


# --- Tiszta üzleti logika (DB nélkül tesztelhető) ------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def compute_due_date(start: datetime, days: int = LOAN_PERIOD_DAYS) -> datetime:
    """Kölcsönzési határidő a kezdőponttól számítva."""
    return start + timedelta(days=days)


def renew_due_date(
    current_due: datetime, now: datetime, days: int = RENEWAL_PERIOD_DAYS
) -> datetime:
    """Hosszabbított határidő: a későbbi időponttól (lejárt esetén a maitól) számolva."""
    base = current_due if current_due > now else now
    return base + timedelta(days=days)


def can_renew(renewed_count: int, max_renewals: int = MAX_RENEWALS) -> bool:
    """Hosszabbítható-e még a kölcsönzés a maximált szám alapján."""
    return renewed_count < max_renewals


# --- Pydantic sémák ------------------------------------------------------

class LoanCreate(BaseModel):
    book_instance_id: UUID
    reader_id: UUID
    branch_id: UUID | None = None


class OverdueRunResult(BaseModel):
    scanned: int
    updated: int


class LoanResponse(BaseModel):
    id: str
    book_instance_id: str
    reader_id: str
    branch_id: str | None
    loan_date: str
    due_date: str
    return_date: str | None
    renewed_count: int
    overdue_fee: float
    fee_paid: bool
    is_returned: bool


def _loan_to_response(row) -> LoanResponse:
    return LoanResponse(
        id=str(row["id"]),
        book_instance_id=str(row["book_instance_id"]),
        reader_id=str(row["reader_id"]),
        branch_id=str(row["branch_id"]) if row["branch_id"] is not None else None,
        loan_date=str(row["loan_date"]),
        due_date=str(row["due_date"]),
        return_date=str(row["return_date"]) if row["return_date"] is not None else None,
        renewed_count=row["renewed_count"],
        overdue_fee=float(row["overdue_fee"]),
        fee_paid=row["fee_paid"],
        is_returned=row["is_returned"],
    )


# --- Végpontok -----------------------------------------------------------

@router.post(
    "",
    response_model=LoanResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_loan(
    data: LoanCreate,
    user: dict = Depends(require_permission("LOAN_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Kölcsönzés: a példány ``on_loan`` lesz, a kiskorú-szabály érvényesül."""
    instance = await pool.fetchrow(
        "SELECT id, status FROM book_instances WHERE id = $1", data.book_instance_id
    )
    if instance is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Példány nem található."
        )
    if instance["status"] != "available":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A példány nem kölcsönözhető (állapot: {instance['status']}).",
        )

    reader = await pool.fetchrow(
        "SELECT id, birth_date, guardian_id, membership_status "
        "FROM readers WHERE id = $1",
        data.reader_id,
    )
    if reader is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Olvasó nem található."
        )
    if reader["membership_status"] != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Az olvasó tagsága nem aktív.",
        )
    if is_minor(reader["birth_date"]) and reader["guardian_id"] is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Kiskorú olvasónak kezes (guardian) nélkül nem adható kölcsön.",
        )

    due_date = compute_due_date(_now())

    # Atomikus: kölcsönzés-rekord + példányállapot egyetlen állításban.
    row = await pool.fetchrow(
        f"""
        WITH new_loan AS (
            INSERT INTO loans (book_instance_id, reader_id, branch_id, due_date)
            VALUES ($1, $2, $3, $4)
            RETURNING {_LOAN_COLUMNS}
        ), _sync AS (
            UPDATE book_instances SET status = 'on_loan' WHERE id = $1
        )
        SELECT {_LOAN_COLUMNS} FROM new_loan
        """,
        data.book_instance_id,
        data.reader_id,
        data.branch_id,
        due_date,
    )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=LOAN_CREATE,
        entity_type=ENTITY_LOAN,
        entity_id=row["id"],
        details={
            "book_instance_id": str(data.book_instance_id),
            "reader_id": str(data.reader_id),
        },
    )
    # Olvasói preferencia-vektor frissítése (3.1) — best-effort, mint az audit.
    await update_reader_preference(pool, data.reader_id)
    return _loan_to_response(row)


@router.get(
    "",
    response_model=list[LoanResponse],
    dependencies=[Depends(require_permission("LOAN_MANAGE"))],
)
async def list_loans(
    reader_id: UUID | None = Query(default=None),
    active_only: bool = Query(default=False, description="Csak a vissza nem hozottak"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Kölcsönzések listája, opcionálisan olvasóra/aktívra szűrve."""
    rows = await pool.fetch(
        f"""
        SELECT {_LOAN_COLUMNS} FROM loans
        WHERE ($1::uuid IS NULL OR reader_id = $1)
          AND ($2 = FALSE OR is_returned = FALSE)
        ORDER BY loan_date DESC
        LIMIT $3 OFFSET $4
        """,
        reader_id,
        active_only,
        limit,
        offset,
    )
    return [_loan_to_response(r) for r in rows]


@router.get(
    "/{loan_id}",
    response_model=LoanResponse,
    dependencies=[Depends(require_permission("LOAN_MANAGE"))],
)
async def get_loan(
    loan_id: UUID,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Egy kölcsönzés lekérdezése azonosító alapján."""
    row = await pool.fetchrow(
        f"SELECT {_LOAN_COLUMNS} FROM loans WHERE id = $1", loan_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Kölcsönzés nem található."
        )
    return _loan_to_response(row)


@router.post(
    "/{loan_id}/return",
    response_model=LoanResponse,
)
async def return_loan(
    loan_id: UUID,
    user: dict = Depends(require_permission("LOAN_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Visszavétel: a kölcsönzés lezárul, a példány ``available`` lesz."""
    loan = await pool.fetchrow(
        "SELECT id, is_returned, book_instance_id FROM loans WHERE id = $1", loan_id
    )
    if loan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Kölcsönzés nem található."
        )
    if loan["is_returned"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A kölcsönzést már visszavették.",
        )

    # Atomikus: kölcsönzés lezárása + példány felszabadítása.
    row = await pool.fetchrow(
        f"""
        WITH ret AS (
            UPDATE loans SET is_returned = TRUE, return_date = now()
            WHERE id = $1
            RETURNING {_LOAN_COLUMNS}
        ), _sync AS (
            UPDATE book_instances SET status = 'available'
            WHERE id = (SELECT book_instance_id FROM ret)
        )
        SELECT {_LOAN_COLUMNS} FROM ret
        """,
        loan_id,
    )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=LOAN_RETURN,
        entity_type=ENTITY_LOAN,
        entity_id=loan_id,
    )
    return _loan_to_response(row)


@router.post(
    "/{loan_id}/renew",
    response_model=LoanResponse,
)
async def renew_loan(
    loan_id: UUID,
    user: dict = Depends(require_permission("LOAN_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Hosszabbítás: új határidő, ha a limit alatt van és nincs rá előjegyzés."""
    loan = await pool.fetchrow(
        "SELECT id, due_date, renewed_count, is_returned, book_instance_id "
        "FROM loans WHERE id = $1",
        loan_id,
    )
    if loan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Kölcsönzés nem található."
        )
    if loan["is_returned"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Visszahozott kölcsönzés nem hosszabbítható.",
        )
    if not can_renew(loan["renewed_count"]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A hosszabbítások száma elérte a maximumot.",
        )

    # Ha a címre valaki előjegyzésben vár, nem hosszabbítható.
    waiting = await pool.fetchval(
        """
        SELECT 1
        FROM reservations res
        JOIN book_instances bi
          ON bi.bibliographic_record_id = res.bibliographic_record_id
        WHERE bi.id = $1 AND res.status = 'waiting'
        LIMIT 1
        """,
        loan["book_instance_id"],
    )
    if waiting:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A címre előjegyzés vár, a kölcsönzés nem hosszabbítható.",
        )

    new_due = renew_due_date(loan["due_date"], _now())
    row = await pool.fetchrow(
        f"""
        UPDATE loans
        SET due_date = $2, renewed_count = renewed_count + 1
        WHERE id = $1
        RETURNING {_LOAN_COLUMNS}
        """,
        loan_id,
        new_due,
    )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=LOAN_RENEW,
        entity_type=ENTITY_LOAN,
        entity_id=loan_id,
        details={"new_due_date": str(new_due), "renewed_count": row["renewed_count"]},
    )
    return _loan_to_response(row)


# --- Késedelmi díj (1.7) -------------------------------------------------

@router.post(
    "/overdue/run",
    response_model=OverdueRunResult,
)
async def run_overdue_fees(
    user: dict = Depends(require_permission("LOAN_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """A késedelmi-díj számítás manuális futtatása (ugyanaz, amit az éjszakai
    háttérfeladat hív). A lejárt, vissza nem hozott kölcsönzések díja frissül,
    maximált összegig. Idempotens: ismételt hívás ugyanazt az eredményt adja."""
    result = await apply_overdue_fees(pool)
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=OVERDUE_RUN,
        details={"scanned": result["scanned"], "updated": result["updated"]},
    )
    return result
