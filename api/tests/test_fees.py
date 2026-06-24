"""Késedelmi díj (1.7) tesztjei — DB nélkül.

A díjszámítás tiszta függvényei közvetlenül; a kötegelt frissítő és a
``POST /loans/overdue/run`` végpont a ``FakePool`` + ``get_current_user``
override párossal. A ``now`` determinisztikussá tételéhez a ``fees._now``-t
monkeypatch-eljük, így az elvárt díjak kiszámíthatók.
"""

from datetime import datetime, timezone
from decimal import Decimal

import fees
from deps import get_current_user
from fees import FEE_PER_DAY, MAX_FEE, compute_overdue_fee, days_overdue

UTC = timezone.utc
NOW = datetime(2026, 6, 24, tzinfo=UTC)
LOAN_A = "11111111-1111-1111-1111-111111111111"
LOAN_B = "22222222-2222-2222-2222-222222222222"
LOAN_C = "33333333-3333-3333-3333-333333333333"


def _override_user(app, permissions):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "u1", "username": "teszt", "role": "x", "permissions": set(permissions),
    }


# --- Tiszta üzleti logika -----------------------------------------------

def test_days_overdue_not_overdue():
    # A határidő még nem járt le → nincs késedelem.
    assert days_overdue(datetime(2026, 6, 30, tzinfo=UTC), NOW) == 0


def test_days_overdue_same_day():
    # Pontosan a határidőn → 0 nap.
    assert days_overdue(NOW, NOW) == 0


def test_days_overdue_counts_full_days():
    assert days_overdue(datetime(2026, 6, 14, tzinfo=UTC), NOW) == 10


def test_days_overdue_grace_period():
    # 10 napos késés, 3 nap türelmi idő → 7 fizetendő nap.
    assert days_overdue(datetime(2026, 6, 14, tzinfo=UTC), NOW, grace_days=3) == 7


def test_compute_fee_not_overdue_is_zero():
    assert compute_overdue_fee(datetime(2026, 6, 30, tzinfo=UTC), NOW) == Decimal("0.00")


def test_compute_fee_linear():
    # 10 nap × napi díj.
    fee = compute_overdue_fee(datetime(2026, 6, 14, tzinfo=UTC), NOW)
    assert fee == FEE_PER_DAY * 10


def test_compute_fee_is_capped():
    # Saját, alacsony maximummal: 10 nap × 50 = 500, de a plafon 100.
    fee = compute_overdue_fee(
        datetime(2026, 6, 14, tzinfo=UTC), NOW,
        per_day=Decimal("50"), max_fee=Decimal("100"),
    )
    assert fee == Decimal("100")


def test_compute_fee_default_cap():
    # Nagyon régi határidő → a díj a maximált összegre korlátozódik.
    fee = compute_overdue_fee(datetime(2020, 1, 1, tzinfo=UTC), NOW)
    assert fee == MAX_FEE


# --- Kötegelt frissítő + végpont ----------------------------------------

def _overdue_handler(rows, captured):
    def handler(query, args):
        if "FROM loans" in query and "due_date <" in query:
            return rows
        if "UPDATE loans" in query:
            captured["ids"], captured["fees"] = args
            return "UPDATE"
        return None

    return handler


def test_run_overdue_updates_only_changed(app, client, use_pool, monkeypatch):
    monkeypatch.setattr(fees, "_now", lambda: NOW)
    _override_user(app, {"LOAN_MANAGE"})
    rows = [
        # 10 napos késés, díj 0 → frissül.
        {"id": LOAN_A, "due_date": datetime(2026, 6, 14, tzinfo=UTC), "overdue_fee": 0},
        # 1 napos késés, díj 0 → frissül.
        {"id": LOAN_B, "due_date": datetime(2026, 6, 23, tzinfo=UTC), "overdue_fee": 0},
        # 2 napos késés, a tárolt díj már helyes (2 × napi) → változatlan.
        {"id": LOAN_C, "due_date": datetime(2026, 6, 22, tzinfo=UTC),
         "overdue_fee": FEE_PER_DAY * 2},
    ]
    captured: dict = {}
    use_pool(_overdue_handler(rows, captured))

    resp = client.post("/loans/overdue/run")
    assert resp.status_code == 200
    assert resp.json() == {"scanned": 3, "updated": 2}
    # Csak a két változó tétel került a kötegelt UPDATE-be, helyes díjjal.
    assert captured["ids"] == [LOAN_A, LOAN_B]
    assert captured["fees"] == [FEE_PER_DAY * 10, FEE_PER_DAY * 1]


def test_run_overdue_no_overdue_loans(app, client, use_pool, monkeypatch):
    monkeypatch.setattr(fees, "_now", lambda: NOW)
    _override_user(app, {"LOAN_MANAGE"})
    captured: dict = {}
    use_pool(_overdue_handler([], captured))

    resp = client.post("/loans/overdue/run")
    assert resp.status_code == 200
    assert resp.json() == {"scanned": 0, "updated": 0}
    assert "ids" not in captured  # nem hívtunk UPDATE-et


def test_run_overdue_unauthenticated_401(client):
    assert client.post("/loans/overdue/run").status_code == 401


def test_run_overdue_forbidden_without_manage(app, client):
    _override_user(app, {"CATALOG_READ"})
    assert client.post("/loans/overdue/run").status_code == 403
