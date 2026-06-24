"""MARC21 import (1.8) tesztjei — DB nélkül.

A leképező tiszta függvényei közvetlenül, pymarc rekordokon; a végpont a
``FakePool`` + ``get_current_user`` override párossal, feltöltött ``.mrc``
bájtokon (a DB-választ a handler szimulálja).
"""

import asyncpg
from pymarc import Field, Record, Subfield

from deps import get_current_user
from marc import (
    parse_records,
    record_to_bib,
    record_to_dublin_core,
    record_to_instances,
)


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


def _record(title: str | None = "Egy cím :", with_item=True, barcode="BC-001") -> Record:
    r = Record()
    r.leader = "00000nam a2200000 a 4500"
    if title is not None:
        r.add_field(Field(tag="245", indicators=["1", "0"], subfields=[
            Subfield("a", title), Subfield("b", "alcím /"), Subfield("c", "Kovács J."),
        ]))
    r.add_field(Field(tag="100", indicators=["1", " "], subfields=[
        Subfield("a", "Kovács, János,"), Subfield("d", "1970-"),
    ]))
    r.add_field(Field(tag="264", indicators=[" ", "1"], subfields=[
        Subfield("a", "Budapest :"), Subfield("b", "Példa Kiadó,"), Subfield("c", "2021."),
    ]))
    r.add_field(Field(tag="020", indicators=[" ", " "],
                      subfields=[Subfield("a", "9789631234567")]))
    r.add_field(Field(tag="041", indicators=[" ", " "], subfields=[Subfield("a", "hun")]))
    r.add_field(Field(tag="520", indicators=[" ", " "],
                      subfields=[Subfield("a", "Rövid leírás.")]))
    r.add_field(Field(tag="650", indicators=[" ", "0"], subfields=[
        Subfield("a", "Irodalom"), Subfield("x", "magyar"),
    ]))
    r.add_field(Field(tag="700", indicators=["1", " "],
                      subfields=[Subfield("a", "Nagy, Béla,")]))
    if with_item:
        r.add_field(Field(tag="949", indicators=[" ", " "], subfields=[
            Subfield("i", barcode), Subfield("b", "MAIN"),
        ]))
    return r


def _mrc_bytes(records) -> bytes:
    return b"".join(rec.as_marc() for rec in records)


# --- Tiszta leképezés ----------------------------------------------------

def test_record_to_bib_fields():
    bib = record_to_bib(_record())
    assert bib["title"] == "Egy cím : alcím"        # 245 $a+$b, ISBD-vég levágva
    assert bib["author"] == "Kovács, János, 1970-"  # 100 $a+$d
    assert bib["publisher"] == "Példa Kiadó"
    assert bib["publication_year"] == 2021
    assert bib["isbn"] == "9789631234567"
    assert bib["language"] == "hun"
    assert bib["description"] == "Rövid leírás"
    assert bib["marc_source"].startswith("=LDR")     # eredeti rekord megőrizve


def test_record_to_dublin_core():
    dc = record_to_dublin_core(_record())
    assert dc["title"] == ["Egy cím : alcím"]
    assert dc["creator"] == ["Kovács, János"]        # 100 $a
    assert dc["contributor"] == ["Nagy, Béla"]       # 700 $a
    assert dc["publisher"] == ["Példa Kiadó"]
    assert dc["date"] == ["2021"]
    assert dc["identifier"] == ["ISBN:9789631234567"]
    assert dc["language"] == ["hun"]
    assert dc["subject"] == ["Irodalom -- magyar"]
    assert dc["description"] == ["Rövid leírás"]


def test_dublin_core_omits_empty_elements():
    minimal = Record()
    minimal.leader = "00000nam a2200000 a 4500"
    minimal.add_field(Field(tag="245", indicators=["1", "0"],
                            subfields=[Subfield("a", "Csak cím")]))
    dc = record_to_dublin_core(minimal)
    assert dc == {"title": ["Csak cím"]}             # a kitöltetlen elemek kimaradnak


def test_record_to_instances():
    assert record_to_instances(_record(barcode="X-9")) == [
        {"barcode": "X-9", "branch_code": "MAIN"},
    ]
    assert record_to_instances(_record(with_item=False)) == []


def test_record_to_bib_without_title_raises():
    import pytest

    with pytest.raises(ValueError):
        record_to_bib(_record(title=None))


def test_parse_records_roundtrip_and_skips_garbage():
    data = _mrc_bytes([_record(), _record(barcode="BC-002")])
    records = list(parse_records(data))
    assert len(records) == 2
    assert record_to_bib(records[0])["title"] == "Egy cím : alcím"


# --- Import végpont ------------------------------------------------------

def _files(data: bytes):
    return {"file": ("test.mrc", data, "application/marc")}


def test_import_marc_success(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        if "bibliographic_records" in query:
            return {"record_id": "r1", "instance_count": 1}
        return None

    use_pool(handler)
    data = _mrc_bytes([_record(barcode="A-1"), _record(barcode="A-2")])
    resp = client.post("/catalog/import/marc", files=_files(data))
    assert resp.status_code == 200
    body = resp.json()
    assert body["records_imported"] == 2
    assert body["instances_imported"] == 2
    assert body["skipped"] == 0
    assert body["errors"] == []


def test_import_marc_skips_record_without_title(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        if "bibliographic_records" in query:
            return {"record_id": "r1", "instance_count": 1}
        return None

    use_pool(handler)
    data = _mrc_bytes([_record(barcode="A-1"), _record(title=None, barcode="A-2")])
    resp = client.post("/catalog/import/marc", files=_files(data))
    assert resp.status_code == 200
    body = resp.json()
    assert body["records_imported"] == 1
    assert body["skipped"] == 1
    assert body["errors"][0]["index"] == 1


def test_import_marc_skips_duplicate_barcode(app, client, use_pool):
    _override_user(app, {"CATALOG_WRITE"})

    def handler(query, args):
        if "bibliographic_records" in query:
            raise asyncpg.UniqueViolationError("duplicate barcode")
        return None

    use_pool(handler)
    data = _mrc_bytes([_record(barcode="DUP")])
    resp = client.post("/catalog/import/marc", files=_files(data))
    assert resp.status_code == 200
    body = resp.json()
    assert body["records_imported"] == 0
    assert body["skipped"] == 1
    assert "vonalkód" in body["errors"][0]["detail"]


def test_import_marc_unauthenticated_401(client):
    resp = client.post("/catalog/import/marc", files=_files(_mrc_bytes([_record()])))
    assert resp.status_code == 401


def test_import_marc_forbidden_without_write(app, client):
    _override_user(app, {"CATALOG_READ"})
    resp = client.post("/catalog/import/marc", files=_files(_mrc_bytes([_record()])))
    assert resp.status_code == 403
