# i18n — többnyelvű felület

A felhasználói felület szövegei innen, nyelvi erőforrásfájlokból jönnek; a kódban
**nincs beégetett szöveg**. A fájlok keretrendszer-függetlenek (egyszerű, beágyazott
JSON kulcs → fordítás), így `i18next`, `vue-i18n` vagy bármilyen i18n-réteg betöltheti
őket az 1.9 frontend kialakításakor.

## Nyelvek

| Kód  | Nyelv    | Szerep                         |
|------|----------|--------------------------------|
| `en` | angol    | **alapértelmezett + forrás/fallback** |
| `hu` | magyar   | fordítás                       |
| `fr` | francia  | fordítás                       |
| `de` | német    | fordítás                       |

**Szabályok**
- Az `en.json` a forrásnyelv: új kulcs először ide kerül, onnan fordul a többi.
- Hiányzó kulcs az `en` értékre esik vissza (a frontend így konfigurálandó).
- A négy fájl kulcskészlete azonos (a CI/teszt ezt ellenőrzi — lásd lent).
- A `{name}` típusú helyőrzők minden nyelvben változatlanok maradnak.

## Könyvtártudományi terminológia (kötelező)

A fordítások **nem szó szerintiek**: az adott nyelv könyvtári/katalogizálási
terminológiáját követik. A kulcsfogalmak:

| Kulcs                  | en                    | hu                  | fr                       | de                          |
|------------------------|-----------------------|---------------------|--------------------------|-----------------------------|
| `catalog.record`       | Bibliographic record  | Bibliográfiai rekord| Notice bibliographique   | Bibliografischer Datensatz  |
| `catalog.copy`         | Copy                  | Példány             | Exemplaire               | Exemplar                    |
| `catalog.callNumber`   | Call number           | Raktári jelzet      | Cote                     | Signatur                    |
| `catalog.author`       | Author                | Szerző              | Auteur                   | Verfasser                   |
| `loan.heading`         | Circulation           | Kölcsönzés          | Prêt                     | Ausleihe                    |
| `loan.overdueFine`     | Overdue fine          | Késedelmi díj       | Pénalité de retard       | Säumnisgebühr               |
| `hold.heading`         | Holds                 | Előjegyzések        | Réservations             | Vormerkungen                |
| `patron.patron`        | Patron                | Olvasó              | Lecteur                  | Benutzer                    |
| `copyStatus.withdrawn` | Withdrawn             | Selejtezett         | Retiré des collections   | Ausgesondert                |

> Új szakkifejezésnél a fenti mintát kövesd (a megfelelő nyelv könyvtári
> terminológiája), ne a hétköznapi/gépi fordítást.

## Fájlszerkezet

```
frontend/i18n/
  README.md
  locales/
    en.json   # alap / forrás
    hu.json
    fr.json
    de.json
```

## Kulcs-egyezés ellenőrzése

Gyors parancs, amely jelzi, ha bármelyik fordításból kulcs hiányzik az `en`-hez képest:

```bash
python3 frontend/i18n/check_keys.py
```
