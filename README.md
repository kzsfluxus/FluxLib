# Könyvtári Rendszer

Reális, karbantartható ILS. Egy nyelv (Python/FastAPI), egy adatbázis
(PostgreSQL + pgvector), egy webes frontend; az AI fázisokra bontva ráépül.

## Indítás

```bash
cp .env.example .env      # állítsd be a jelszót
docker compose up --build
```

- API: http://localhost:8000  (dokumentáció: /docs)
- Életjel: http://localhost:8000/health
- DB-ellenőrzés: http://localhost:8000/health/db  → `seeded_roles: 3` ha minden rendben

A `db/schema.sql` az adatbázis első indulásakor automatikusan lefut
(táblák + szerepkör/jogosultság seed).

## Jelenlegi állapot

- [x] 1.1 Projekt-alap (Compose, FastAPI, health végpontok)
- [x] 1.2 Adatbázis-séma (ILS alaptáblák, indexek, RBAC seed)
- [ ] 1.3 Hitelesítés + RBAC  ← következő
- [ ] 1.4 Olvasókezelés
- [ ] 1.5 Katalógus
- [ ] 1.6 Kölcsönzés
- [ ] 1.7 Késedelmi díj
- [ ] 1.8 MARC21 import
- [ ] 1.9 Webes frontend
- [ ] 1.10 Audit + tesztek

A teljes részfeladat-lista: `Konyvtari_rendszer_feladatlista.md`.
