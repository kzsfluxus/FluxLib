"""MARC21 import (1.8) — pymarc-alapú beolvasás és leképezés.

Tiszta, **adatbázis nélkül tesztelhető** függvények: egy pymarc ``Record`` →
a ``bibliographic_records`` mezőire képzett dict (cím, szerző, kiadó, év, ISBN,
nyelv, leírás), **Dublin Core** (``dublin_core`` JSONB) előállítással, az
**eredeti rekord megőrzésével** (``marc_source``), és a fizikai **példányok**
(``book_instances``) kinyerésével.

A példányok a **949** helyi tételmezőből származnak: vonalkód a ``$i``,
telephely-kód a ``$b`` almezőben (modulkonstansokkal felülírható). A nem
értelmezhető MARC rekordokat a beolvasó kihagyja, így egyetlen hibás rekord
nem állítja meg a teljes importot.
"""

import io
import re

from pymarc import MARCReader, Record

# Helyi tételmező-konvenció (példányok).
ITEM_FIELD = "949"
ITEM_BARCODE_SF = "i"
ITEM_BRANCH_SF = "b"

# ISBD-záróírásjelek, amiket a strukturált mezőkről levágunk.
_ISBD_TRAILING = " /:;,.="


def _clean(value: str | None) -> str | None:
    """ISBD-záróírásjelek és körülvevő szóközök levágása; üresből ``None``."""
    if value is None:
        return None
    cleaned = value.strip().rstrip(_ISBD_TRAILING).strip()
    return cleaned or None


def _year(value: str | None) -> int | None:
    """Első négyjegyű évszám kinyerése (pl. ``"c2021."`` → ``2021``)."""
    if not value:
        return None
    match = re.search(r"\d{4}", value)
    return int(match.group()) if match else None


def _subfield_values(record: Record, tags: tuple[str, ...], *codes: str) -> list[str]:
    """A megadott mezők megadott almezőinek tisztított, nem üres értékei."""
    out: list[str] = []
    for tag in tags:
        for field in record.get_fields(*[tag]):
            for value in field.get_subfields(*codes):
                cleaned = _clean(value)
                if cleaned:
                    out.append(cleaned)
    return out


def _languages(record: Record) -> list[str]:
    """Nyelvkódok a 041 ``$a``-ból, vagy a 008 (35–37) pozícióból."""
    langs: list[str] = []
    for field in record.get_fields("041"):
        for code in field.get_subfields("a"):
            code = code.strip()
            if code and code not in langs:
                langs.append(code)
    if not langs:
        control = record.get_fields("008")
        if control and len(control[0].data) >= 38:
            code = control[0].data[35:38].strip()
            if code and set(code) != {"|"}:
                langs.append(code)
    return langs


def _subjects(record: Record) -> list[str]:
    """Tárgyszavak a 6xx mezőkből, az aldivíziókat ``--``-rel összefűzve."""
    out: list[str] = []
    for tag in ("600", "610", "611", "630", "650", "651"):
        for field in record.get_fields(tag):
            parts = [
                _clean(v)
                for v in field.get_subfields("a", "x", "y", "z")
            ]
            joined = " -- ".join(p for p in parts if p)
            if joined:
                out.append(joined)
    return out


def record_to_dublin_core(record: Record) -> dict:
    """A rekord Dublin Core (DCMI) leképezése — csak a kitöltött elemekkel.

    Minden elem lista (a DCMI-elemek ismételhetők), az üresek kimaradnak.
    """
    dc: dict[str, list[str]] = {}

    def put(key: str, values: list[str]) -> None:
        if values:
            dc[key] = values

    title = _clean(record.title)
    put("title", [title] if title else [])
    put("creator", _subfield_values(record, ("100", "110", "111"), "a"))
    put("contributor", _subfield_values(record, ("700", "710", "711"), "a"))
    publisher = _clean(record.publisher)
    put("publisher", [publisher] if publisher else [])
    year = _year(record.pubyear)
    put("date", [str(year)] if year else [])
    put("identifier", [f"ISBN:{record.isbn}"] if record.isbn else [])
    put("language", _languages(record))
    put("subject", _subjects(record))
    put("description", _subfield_values(record, ("520",), "a"))
    return dc


def record_to_bib(record: Record) -> dict:
    """Egy MARC rekord → ``bibliographic_records`` mezőkre képzett dict.

    A cím (245) kötelező; hiányában ``ValueError``. Az eredeti rekord az
    ``marc_source``-ban (szöveges MARC-reprezentáció) marad meg.
    """
    title = _clean(record.title)
    if not title:
        raise ValueError("A MARC rekordban nincs cím (245).")

    langs = _languages(record)
    descriptions = _subfield_values(record, ("520",), "a")
    isbn = record.isbn
    return {
        "title": title,
        "author": _clean(record.author),
        "publisher": _clean(record.publisher),
        "publication_year": _year(record.pubyear),
        "isbn": isbn[:20] if isbn else None,
        "language": langs[0][:10] if langs else None,
        "description": descriptions[0] if descriptions else None,
        "dublin_core": record_to_dublin_core(record),
        "marc_source": str(record),
    }


def record_to_instances(record: Record) -> list[dict]:
    """Példányok kinyerése a helyi tételmezőből (vonalkód + telephely-kód)."""
    instances: list[dict] = []
    for field in record.get_fields(ITEM_FIELD):
        barcodes = field.get_subfields(ITEM_BARCODE_SF)
        if not barcodes or not barcodes[0].strip():
            continue
        branch = field.get_subfields(ITEM_BRANCH_SF)
        instances.append(
            {
                "barcode": barcodes[0].strip(),
                "branch_code": branch[0].strip() if branch else None,
            }
        )
    return instances


def parse_records(data: bytes):
    """MARC21 (.mrc) bájtfolyam beolvasása; a hibás rekordokat kihagyja."""
    reader = MARCReader(
        io.BytesIO(data),
        to_unicode=True,
        force_utf8=True,
        utf8_handling="replace",
    )
    for record in reader:
        if record is not None:
            yield record
