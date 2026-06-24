"""Olvasókezelés (1.4) — CRUD végpontok.

Az olvasók (``readers``) a könyvtár fizikai tagjai; ez a modul az ő
regisztrációjukat, szerkesztésüket és lekérdezésüket fedi le.

Kulcs üzleti szabályok:

- Az **életkor** és a **kiskorúság** nem tárolt adat: a ``birth_date``-ből
  az alkalmazásrétegben számoljuk (lásd :func:`compute_age`, :func:`is_minor`),
  mert az életkor időfüggő, nem lehet ``GENERATED COLUMN``.
- **Kiskorú** olvasó nem rögzíthető teljes jogú (``active``) tagként **kezes**
  (``guardian_id``) nélkül. A kezes maga nem lehet kiskorú, és az olvasó nem
  lehet a saját kezese.

Jogosultságok: ``READER_READ`` az olvasáshoz, ``READER_WRITE`` a módosításhoz.
"""

from datetime import date
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field

from audit import (
    ENTITY_READER,
    READER_CREATE,
    READER_DELETE,
    READER_UPDATE,
    record_audit,
)
from db import get_pool
from deps import require_permission

router = APIRouter(prefix="/readers", tags=["readers"])

# A magyar szabályozás szerint a nagykorúság 18 év.
ADULT_AGE = 18

# A RETURNING/SELECT lekérdezésekben mindig ezt az oszloplistát használjuk,
# hogy a sorból egységesen építhessük a választ (lásd :func:`_to_response`).
_COLUMNS = (
    "id, full_name, birth_date, email, phone, address, "
    "membership_status, guardian_id, registered_at"
)


# --- Tiszta üzleti logika (DB nélkül tesztelhető) ------------------------

def compute_age(birth_date: date | None, *, today: date | None = None) -> int | None:
    """Betöltött életkor évben a ``birth_date`` alapján.

    ``None`` születési dátumnál ``None`` (ismeretlen életkor). A ``today``
    paraméter a determinisztikus teszteléshez injektálható.
    """
    if birth_date is None:
        return None
    today = today or date.today()
    years = today.year - birth_date.year
    # Ha idén még nem volt a születésnap, egy évet levonunk.
    if (today.month, today.day) < (birth_date.month, birth_date.day):
        years -= 1
    return years


def is_minor(birth_date: date | None, *, today: date | None = None) -> bool:
    """Kiskorú-e az olvasó. Ismeretlen (``None``) dátumot nem tekintünk kiskorúnak."""
    age = compute_age(birth_date, today=today)
    return age is not None and age < ADULT_AGE


def guardian_required(
    birth_date: date | None,
    membership_status: str,
    guardian_id: UUID | None,
    *,
    today: date | None = None,
) -> bool:
    """Igaz, ha kezes kötelező lenne, de hiányzik.

    Kezes csak teljes jogú (``active``) kiskorúhoz kell — a felfüggesztett
    vagy lejárt tagság nem aktív kölcsönzői jogviszony.
    """
    return (
        membership_status == "active"
        and is_minor(birth_date, today=today)
        and guardian_id is None
    )


# --- Pydantic sémák ------------------------------------------------------

MembershipStatus = Field(default="active", pattern="^(active|suspended|expired)$")


class ReaderCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=255)
    birth_date: date | None = None
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = None
    membership_status: str = MembershipStatus
    guardian_id: UUID | None = None


class ReaderUpdate(BaseModel):
    """Részleges frissítés: csak a megadott mezők módosulnak."""

    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    birth_date: date | None = None
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = None
    membership_status: str | None = Field(
        default=None, pattern="^(active|suspended|expired)$"
    )
    guardian_id: UUID | None = None


class ReaderResponse(BaseModel):
    id: str
    full_name: str
    birth_date: date | None
    email: str | None
    phone: str | None
    address: str | None
    membership_status: str
    guardian_id: str | None
    registered_at: str
    age: int | None
    is_minor: bool


def _to_response(row) -> ReaderResponse:
    """Adatbázis-sor → válaszmodell, a számított életkor-mezőkkel együtt."""
    return ReaderResponse(
        id=str(row["id"]),
        full_name=row["full_name"],
        birth_date=row["birth_date"],
        email=row["email"],
        phone=row["phone"],
        address=row["address"],
        membership_status=row["membership_status"],
        guardian_id=str(row["guardian_id"]) if row["guardian_id"] is not None else None,
        registered_at=str(row["registered_at"]),
        age=compute_age(row["birth_date"]),
        is_minor=is_minor(row["birth_date"]),
    )


async def _validate_guardian(
    pool: asyncpg.Pool, guardian_id: UUID, reader_id: UUID | None
) -> None:
    """A megadott kezes érvényességének ellenőrzése.

    A kezes létezzen, ne legyen kiskorú, és az olvasó ne legyen a saját kezese.
    """
    if reader_id is not None and guardian_id == reader_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Az olvasó nem lehet a saját kezese.",
        )
    guardian = await pool.fetchrow(
        "SELECT id, birth_date FROM readers WHERE id = $1", guardian_id
    )
    if guardian is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A megadott kezes nem létezik.",
        )
    if is_minor(guardian["birth_date"]):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A kezes nem lehet kiskorú.",
        )


# --- Végpontok -----------------------------------------------------------

@router.post(
    "",
    response_model=ReaderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_reader(
    data: ReaderCreate,
    user: dict = Depends(require_permission("READER_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Új olvasó rögzítése. Teljes jogú kiskorúhoz kezes kötelező."""
    if guardian_required(data.birth_date, data.membership_status, data.guardian_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Kiskorú olvasó kezes (guardian_id) nélkül nem rögzíthető "
            "teljes jogú (active) tagként.",
        )
    if data.guardian_id is not None:
        await _validate_guardian(pool, data.guardian_id, reader_id=None)

    row = await pool.fetchrow(
        f"""
        INSERT INTO readers
            (full_name, birth_date, email, phone, address,
             membership_status, guardian_id)
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        RETURNING {_COLUMNS}
        """,
        data.full_name,
        data.birth_date,
        data.email,
        data.phone,
        data.address,
        data.membership_status,
        data.guardian_id,
    )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=READER_CREATE,
        entity_type=ENTITY_READER,
        entity_id=row["id"],
        details={"full_name": row["full_name"]},
    )
    return _to_response(row)


@router.get(
    "",
    response_model=list[ReaderResponse],
    dependencies=[Depends(require_permission("READER_READ"))],
)
async def list_readers(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Olvasók lapozható listája (legutóbb regisztrált elöl)."""
    rows = await pool.fetch(
        f"""
        SELECT {_COLUMNS} FROM readers
        ORDER BY registered_at DESC
        LIMIT $1 OFFSET $2
        """,
        limit,
        offset,
    )
    return [_to_response(r) for r in rows]


@router.get(
    "/{reader_id}",
    response_model=ReaderResponse,
    dependencies=[Depends(require_permission("READER_READ"))],
)
async def get_reader(
    reader_id: UUID,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Egy olvasó lekérdezése azonosító alapján."""
    row = await pool.fetchrow(
        f"SELECT {_COLUMNS} FROM readers WHERE id = $1", reader_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Olvasó nem található."
        )
    return _to_response(row)


@router.patch(
    "/{reader_id}",
    response_model=ReaderResponse,
)
async def update_reader(
    reader_id: UUID,
    data: ReaderUpdate,
    user: dict = Depends(require_permission("READER_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Olvasó részleges módosítása; a kezes-szabály a frissített állapotra érvényes."""
    current = await pool.fetchrow(
        f"SELECT {_COLUMNS} FROM readers WHERE id = $1", reader_id
    )
    if current is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Olvasó nem található."
        )

    fields = data.model_dump(exclude_unset=True)
    if not fields:
        return _to_response(current)

    # A frissítés utáni (effektív) állapot a kezes-szabály ellenőrzéséhez.
    eff_birth = fields.get("birth_date", current["birth_date"])
    eff_status = fields.get("membership_status", current["membership_status"])
    eff_guardian = fields.get("guardian_id", current["guardian_id"])

    if guardian_required(eff_birth, eff_status, eff_guardian):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Kiskorú olvasó kezes (guardian_id) nélkül nem tartható "
            "teljes jogú (active) tagként.",
        )
    if "guardian_id" in fields and fields["guardian_id"] is not None:
        await _validate_guardian(pool, fields["guardian_id"], reader_id=reader_id)

    # Dinamikus SET-lista a megadott mezőkből.
    set_parts = [f"{name} = ${i}" for i, name in enumerate(fields, start=1)]
    values = list(fields.values())
    values.append(reader_id)
    row = await pool.fetchrow(
        f"""
        UPDATE readers SET {", ".join(set_parts)}
        WHERE id = ${len(values)}
        RETURNING {_COLUMNS}
        """,
        *values,
    )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=READER_UPDATE,
        entity_type=ENTITY_READER,
        entity_id=reader_id,
        details={"changed": sorted(fields)},
    )
    return _to_response(row)


@router.delete(
    "/{reader_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_reader(
    reader_id: UUID,
    user: dict = Depends(require_permission("READER_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Olvasó „törlése” — auditálhatóság miatt a tagság ``expired`` lesz (soft delete)."""
    row = await pool.fetchrow(
        """
        UPDATE readers SET membership_status = 'expired'
        WHERE id = $1
        RETURNING id
        """,
        reader_id,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Olvasó nem található."
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=READER_DELETE,
        entity_type=ENTITY_READER,
        entity_id=reader_id,
    )
