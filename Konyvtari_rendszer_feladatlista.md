# Könyvtári Rendszer — Részfeladatok fázisonként

> Egymásra épülő részfeladatok. Minden feladatnál szerepel, **mire épül** (`függ:`)
> és **mikor tekinthető késznek** (`kész, ha:`). A sorrend a függőségeket követi.

---

## Átfogó elvek (minden fázisra érvényes)

**Többnyelvű felület (i18n).**
A felhasználói felület többnyelvű. **Alapértelmezett nyelv: angol (`en`)**, emellett
kötelező a **magyar (`hu`)**, **francia (`fr`)** és **német (`de`)** változat. A felület
szövegei nem lehetnek beégetve: nyelvi erőforrásfájlokból (kulcs → fordítás) jönnek,
a hiányzó kulcs az alapértelmezett nyelvre esik vissza.
**Kiemelten fontos:** a fordítások mindig **könyvtártudományi szempontból helyesek**
legyenek — a szakkifejezések (pl. *kölcsönzés*, *előjegyzés*, *példány*, *bibliográfiai
rekord*, *katalógus*, *késedelmi díj*) az adott nyelv könyvtári/katalogizálási
terminológiáját kövessék, ne szó szerinti, hétköznapi fordítást.
Az i18n erőforrás-struktúra előkészítése a `frontend/i18n/locales/` alatt történik
(`en`, `hu`, `fr`, `de`), és az 1.9 frontend erre épül.

---

## 1. fázis — Mag (működő ILS)

**1.1 — Projekt-alap**
Repo-struktúra, FastAPI-csontváz, Docker Compose (API + PostgreSQL+pgvector), `.env`-kezelés, `/health` és `/health/db` végpont.
`függ:` —
`kész, ha:` `docker compose up` után az API fut, és a `/health/db` zöld.

**1.2 — Adatbázis-séma**
Alaptáblák (`roles`, `permissions`, `role_permissions`, `users`, `readers`, `branches`, `bibliographic_records`, `book_instances`, `loans`, `reservations`, `audit_log`), indexek, kezdő seed (szerepkörök, jogosultságok).
`függ:` 1.1
`kész, ha:` a séma az adatbázis indulásakor automatikusan betöltődik, a seed szerepkörök léteznek.

**1.3 — Hitelesítés + RBAC**
Jelszó-hash (argon2/bcrypt), bejelentkezés (JWT vagy session), szerepkör-ellenőrző FastAPI-függőség (`require_permission`).
`függ:` 1.2
`kész, ha:` védett végpont csak megfelelő jogosultsággal érhető el, jogosulatlan kérés 403-at ad.

**1.4 — Olvasókezelés (CRUD)**
Olvasó regisztráció/szerkesztés/lekérdezés, kiskorú-számítás (`birth_date` alapján), kezes (`guardian_id`) hozzárendelés és validáció.
`függ:` 1.2, 1.3
`kész, ha:` kiskorú olvasó kezes nélkül nem rögzíthető teljes jogúként, az életkor a `birth_date`-ből származik.

**1.5 — Katalógus (CRUD)**
Bibliográfiai rekord + könyvpéldányok kezelése, példányállapot (`available` / `on_loan` / `reserved` / `withdrawn` / `lost`), telephely-hozzárendelés.
`függ:` 1.2, 1.3
`kész, ha:` egy címhez több példány vehető fel, mindegyik önálló állapottal és vonalkóddal.

**1.6 — Kölcsönzési modul**
Kölcsönzés / visszavétel / hosszabbítás / előjegyzés. Kölcsönzéskor kezesi ellenőrzés kiskorúnál, példányállapot-szinkron, határidő-számítás.
`függ:` 1.4, 1.5
`kész, ha:` kölcsönzéskor a példány `on_loan` lesz, visszavételkor `available`, és a kiskorú-szabály érvényesül.

**1.7 — Késedelmi díj**
Éjszakai háttérfeladat, amely a lejárt, vissza nem hozott kölcsönzésekre kiszámítja és frissíti a díjat, érvényesítve a maximált összeget. (Üzleti logika az alkalmazásrétegben, tesztelhetően — nem tárolt eljárásban.)
`függ:` 1.6
`kész, ha:` a feladat lefuttatása után a lejárt tételeken helyes, maximált díj jelenik meg.

**1.8 — MARC21 import**
`pymarc`-alapú beolvasás, leképezés a `bibliographic_records` sémára, az eredeti rekord megőrzése (`marc_source`), Dublin Core előállítása (`dublin_core` JSONB).
`függ:` 1.5
`kész, ha:` egy `.mrc` fájlból a címek és példányok hibamentesen betöltődnek.

**1.9 — Minimális webes frontend**
Katalógus-lista és -keresés, olvasói profil, kölcsönzési felület. Reszponzív, mobilt is lefedi.
**Többnyelvű (i18n):** alapnyelv angol (`en`), továbbá magyar (`hu`), francia (`fr`) és
német (`de`); a szövegek nyelvi erőforrásfájlokból jönnek (lásd *Átfogó elvek*).
A fordítások könyvtártudományi szempontból helyesek (szakterminológia, nem szó szerinti
fordítás); nyelvváltó a felületen, a választott nyelv megmarad (pl. localStorage).
`függ:` 1.4, 1.5, 1.6
`kész, ha:` egy könyvtáros a böngészőből végig tud vinni egy kölcsönzést, és a felület
mind a négy nyelven szakszerűen, beégetett szöveg nélkül megjelenik (alapértelmezés: angol).

**1.10 — Audit-napló + alap tesztek + telepítés-ellenőrzés**
Lényeges műveletek naplózása (`audit_log`), kulcsfolyamatok automata tesztje, Compose-alapú tiszta indulás ellenőrzése.
`függ:` 1.3–1.9
`kész, ha:` üres adatbázisról indulva a rendszer feláll, és a kölcsönzési teszt zöld.

---

## 2. fázis — Keresés

**2.1 — Teljes szöveges keresés (FTS)**
`tsvector` oszlop a katalóguson, GIN index, magyar konfiguráció (`unaccent` + ékezet-érzéketlenség), keresési végpont.
`függ:` 1.5
`kész, ha:` cím/szerző/leírás szerint ékezet-toleráns találatok jönnek, rangsorolva.

**2.2 — Fazettás böngészés**
Szűrés szerző, kiadási év, nyelv, elérhetőség és (később) téma szerint.
`függ:` 2.1
`kész, ha:` a találatok szűrhetők, a fazetták darabszámot mutatnak.

**2.3 — Embedding-pipeline**
`sentence-transformers` (többnyelvű modell) integráció, `embedding VECTOR(...)` oszlop, embedding-generálás állománygyarapításkor + visszamenőleges feltöltés a meglévő rekordokra.
`függ:` 1.5, 1.8
`kész, ha:` minden katalógusrekordhoz tartozik embedding a pgvectorban.

**2.4 — Szemantikus keresés**
Lekérdezés-embedding → pgvector hasonlósági keresés (koszinusz/L2), végpont.
`függ:` 2.3
`kész, ha:` jelentés szerinti (nem csak kulcsszavas) találatok jönnek vissza.

**2.5 — Hibrid rangsor**
Az FTS és a szemantikus eredmény összefésülése egyetlen, súlyozott találati listába.
`függ:` 2.1, 2.4
`kész, ha:` a hibrid lista jobb relevanciát ad, mint külön-külön bármelyik.

---

## 3. fázis — AI-szolgáltatások

**3.1 — Olvasói preferencia-embedding**
A kölcsönzési/keresési előzményekből aggregált preferencia-vektor előállítása.
`függ:` 2.3
`kész, ha:` egy olvasóhoz előzményei alapján kiszámítható egy stabil preferencia-vektor.

**3.2 — Tartalom-alapú ajánló**
A preferencia-vektorhoz legközelebbi, még nem ismert dokumentumok ajánlása (pgvector).
`függ:` 3.1
`kész, ha:` az ajánlások relevánsak, és kiszűrik a már kölcsönzött tételeket.

**3.3 — Helyi LLM integráció (Ollama)**
Ollama-kapcsolat, prompt-sablon, hibakezelés (időtúllépés, elérhetetlenség).
`függ:` — (infrastruktúra)
`kész, ha:` egy teszt-prompt helyi modellről determinisztikusan választ ad.

**3.4 — RAG tudásbázis**
Szabályzat / GYIK / nyitvatartás szövegeinek darabolása (chunkolás) és embeddingelése a pgvectorba.
`függ:` 2.3
`kész, ha:` a tudásbázis kereshető szemantikusan, forrásmegjelöléssel.

**3.5 — RAG-chatbot végpont**
Kérdés-embedding → releváns részletek lekérése (pgvector) → helyi LLM válaszgenerálás → forráshivatkozás. Ha nincs fedezet a kontextusban, ezt jelzi.
`függ:` 3.3, 3.4
`kész, ha:` a chatbot a tudásbázisra alapozva, forrással válaszol, és kontextuson kívüli kérdést elhárít.

**3.6 — Frontend: ajánlások + chat**
Ajánlások az olvasói profilban, beszélgetőfelület a katalógusban.
`függ:` 3.2, 3.5
`kész, ha:` az olvasó a felületen kap ajánlásokat és tud chatelni.

---

## 4. fázis — Digitális / webarchívum (csak valós igény esetén)

**4.1 — Webcrawl + WARC archiválás**
Ütemezett letöltés (`requests`/`httpx`), szabványos WARC mentés (`warcio`).
`függ:` — (infrastruktúra)
`kész, ha:` egy URL-lista archiválódik WARC formátumban, naplózva.

**4.2 — Tartalomkinyerés**
Fő szöveg és metaadat kinyerése `trafilatura`-val, JSONB tárolás (nem MongoDB).
`függ:` 4.1
`kész, ha:` a WARC-ból tiszta szöveg és metaadat áll elő, tárolva.

**4.3 — OCR**
Szkennelt anyagok és beágyazott PDF-ek szövegesítése `Tesseract`-tel (`lang='hun'`).
`függ:` 4.2
`kész, ha:` képi anyagból kereshető szöveg lesz.

**4.4 — NLP-feldolgozás**
Súlyozott kulcsszó (`KeyBERT`), entitásfelismerés (`spaCy`/`huspacy`), témamodellezés (`BERTopic`).
`függ:` 4.2
`kész, ha:` a tartalmakhoz kulcsszó, entitás és téma társul.

**4.5 — Metaadat + indexelés**
Az AI-metaadat Dublin Core JSONB-vé alakítása, embedding-indexelés a 2.3 pipeline-ba.
`függ:` 4.4, 2.3
`kész, ha:` az archivált tartalmak ugyanúgy kereshetők, mint a katalógus.

**4.6 — Különgyűjteményi keresőfelület**
Természetes nyelvű, szemantikus keresőfelület a különgyűjteményekhez.
`függ:` 4.5, 2.4
`kész, ha:` a kutató természetes nyelven, szemantikusan keres az archívumban.

---

## Indulás

Az **1.1**–**1.10** részfeladat elkészült (az **1. fázis lezárult**): futtatható projekt-csontváz,
teljes adatbázis-séma, hitelesítés + RBAC (JWT, argon2, `require_permission`),
olvasókezelés (CRUD + kiskorú/kezes logika), katalógus (bibliográfiai rekord +
példányok CRUD), kölcsönzési modul (kölcsönzés/visszavétel/hosszabbítás +
előjegyzés), késedelmi díj (éjszakai APScheduler-feladat + manuális
`POST /loans/overdue/run`, maximált díjjal), MARC21 import (`pymarc`, leképezés
a sémára, Dublin Core, az eredeti rekord megőrzése, `POST /catalog/import/marc`),
valamint a minimális webes frontend (Vue 3 + Vite + Tailwind + vue-i18n;
katalógus, olvasói profil, kölcsönzési felület; en/hu/fr/de, beégetett szöveg
nélkül, localStorage-ban megőrzött nyelvválasztással), valamint az audit-napló
(lényeges műveletek best-effort naplózása az `audit_log`-ba + `GET /audit` a
`USER_MANAGE` joghoz kötve, automata tesztekkel és a `scripts/deploy_check.sh`
tiszta Compose-indulás-ellenőrzéssel).

A **2. fázis (Keresés)** folyamatban: a **2.1 — Teljes szöveges keresés** kész
(`hungarian_unaccent` szövegkeresési konfiguráció, súlyozott generált
`search_vector` tsvector + GIN index, ékezet-toleráns rangsorolt
`GET /catalog/search`, idempotens migráció a `db/migrations/` alatt, valamint a
katalógus-nézet keresősávjának bekötése). A **2.2 — Fazettás böngészés** is kész
(`GET /catalog/browse`: szerző / kiadási év / nyelv / elérhetőség szerinti
szűrés + opcionális FTS, fazetta-darabszámokkal — minden fazetta a saját
dimenziója nélkül számol —, valamint a katalógus-nézet fazetta-oldalsávja). A
**2.3 — Embedding-pipeline** szintén kész (`embedding vector(384)` oszlop,
többnyelvű `sentence-transformers` modell az `embeddings.py`-ban lusta
betöltéssel és best-effort írással; embedding-generálás rekord-létrehozáskor /
-módosításkor és MARC-importkor, valamint visszamenőleges feltöltés a
`POST /catalog/embeddings/backfill` végponttal és a
`scripts/backfill_embeddings.py` szkripttel).

Ezzel a **2. fázis lezárult**: a **2.4 — Szemantikus keresés** (HNSW koszinusz-
index, `GET /catalog/search/semantic`: lekérdezés-embedding → pgvector `<=>`
hasonlóság, score szerint rangsorolva) és a **2.5 — Hibrid rangsor**
(`GET /catalog/search/hybrid`: az FTS és a szemantikus rangsor Reciprocal Rank
Fusion-fúziója egyetlen súlyozott listába, valamint a katalógus-nézet
böngészés / szemantikus / hibrid mód-választója) is kész.

A **3. fázis (AI-szolgáltatások)** folyamatban: a **3.1 — Olvasói
preferencia-embedding** kész (`readers.preference_embedding vector(384)`: a
kölcsönzési/előjegyzési előzmények rekord-embeddingjeinek súlyozott, időben
lecsengő átlaga egységvektorrá normalizálva — a kölcsönzés erősebb jelzés, mint
az előjegyzés, a fél-élet env-ből hangolható; best-effort frissítés
kölcsönzéskor és előjegyzéskor, kézi újraszámítás a
`POST /readers/{id}/preference/rebuild` és a kötegelt
`POST /readers/preferences/rebuild` végponttal, lekérdezés a
`GET /readers/{id}/preference` végponttal). A **3.2 — Tartalom-alapú ajánló**
is kész (`GET /readers/{id}/recommendations`: a preferencia-vektorhoz
legközelebbi címek pgvector koszinusz-hasonlósággal, score szerint rangsorolva;
a már kölcsönzött és az aktívan előjegyzett címek kizárva, opcionális
`available_only` szűrővel). A **3.3 — Helyi LLM integráció (Ollama)** is kész
(`ollama` szolgáltatás a Compose-ban, `llm.py` httpx-kliens determinisztikus
generálással — temperature=0 + fix seed —, prompt-sablon a 3.5 RAG-nek
előkészítve; `POST /ai/generate` teszt-prompt végpont és `GET /ai/health`
állapot-végpont; hibakezelés: időtúllépés → 504, elérhetetlen Ollama → 503 —
az API az Ollama nélkül is működik). A **3.4 — RAG tudásbázis** is kész
(`knowledge_chunks` tábla HNSW koszinusz-indexszel; bekezdés-határos,
determinisztikus darabolás a `knowledge.py`-ban; forrásonként idempotens
betöltés a `POST /knowledge/documents` végponttal vagy a
`scripts/load_knowledge.py` szkripttel a `db/knowledge/*.md` mintafájlokból;
szemantikus keresés forrásmegjelöléssel — `source`/`title`/`chunk_index` —
a `GET /knowledge/search` végponton). A **3.5 — RAG-chatbot végpont** is kész
(`POST /ai/chat`: kérdés-embedding → releváns darabok a tudásbázisból →
helyi LLM válasz számozott forráshivatkozással — a válasz `sources` listája a
promptbeli [n] sorszámokat követi; a kontextuson kívüli kérdést két rétegben
hárítja: hasonlósági küszöb alatt az LLM meghívása nélkül, fix válasszal —
`grounded: false` —, találat esetén pedig a rendszerprompt köti a modellt a
kontextushoz).

Ezzel a **3. fázis lezárult**: a **3.6 — Frontend: ajánlások + chat** is kész
(az olvasói profil a kölcsönzések alatt tartalom-alapú ajánlásokat mutat
hasonlósági százalékkal — üres állapota jelzi, hogy előzményből épül; a
katalógus-nézetben kapcsolható „Könyvtári asszisztens" chat-panel a
`POST /ai/chat`-re építve: forráshivatkozások a válasz alatt, a fedezet
nélküli válasz borostyán színnel, az LLM/embedding kiesése — 503/504 — a
beszélgetésben jelezve; i18n kulcsok en/hu/fr/de nyelven, kulcs-paritás
ellenőrizve).

A **4. fázis (digitális/webarchívum)** valós igény alapján elindult: a
**4.1 — Webcrawl + WARC archiválás** kész (az archiválandó URL-lista az
`archive_targets` táblában él — `is_active` kapcsolóval szüneteltethető a
napló megtartásával —, a letöltések naplója az append-only `archive_captures`
táblában; egy futás — `archive.run_archive` — az aktív célokat httpx-szel
letölti, és egyetlen időbélyeges, tömörített WARC állományba írja — warcinfo
fejrekord + válasz-rekordok, `warcio` — az `archive_data` kötetbe; a nem-2xx
válasz is archiválódik, csak a hálózati hiba számít sikertelennek, és egy
hibás URL nem állítja meg a futást; éjszakai ütemezett futás az
`ARCHIVE_CRAWL_HOUR` órában + manuális `POST /archive/run`; cél-CRUD és
napló-lekérdezés az `/archive` végpontokon, `USER_MANAGE` joghoz kötve;
idempotens migráció a `db/migrations/4.1_web_archive.sql` alatt). A
**4.2 — Tartalomkinyerés** is kész (a kinyerés a WARC-ok fölötti külön menet —
a WARC marad az igazságforrás, a kinyerés jobb kinyerővel bármikor
megismételhető: az `extract.py` a még feldolgozatlan sikeres letöltéseket
WARC-onként egy olvasással veszi elő, és `trafilatura`-val nyeri ki a fő
szöveget — navigáció és lábléc nélkül — a metaadatokkal (szerző, dátum,
nyelv …) együtt, amelyek JSONB-ben tárolódnak az `archive_documents` táblában;
letöltésenként egy sor készül `extracted`/`empty`/`unsupported` kimenetellel,
így az újrafuttatás idempotens; a hiányzó WARC csak naplózódik, helyreállítás
után az érintett letöltések újra sorra kerülnek; az éjszakai feladat a crawl
után a kinyerést is futtatja, kézi indítás a `POST /archive/extract/run`
végponton, böngészés a `GET /archive/documents` (+`/{id}`) végpontokon;
idempotens migráció a `db/migrations/4.2_content_extraction.sql` alatt). A
**4.3 — OCR** is kész (az `ocr.py` a 4.2 által `unsupported`-nak hagyott
képi és PDF letöltéseket alakítja kereshető szöveggé Tesseracttal,
`lang='hun'` — a bináris és a magyar nyelvi csomag az API-image része; a
PDF-eknél oldalanként dől el: a beágyazott szövegréteg OCR nélkül kerül át
— `extracted` —, a szkennelt oldal PyMuPDF-fel képpé renderelve Tesseracttal
olvasva — `ocr` státusz —, így a vegyes PDF is jól jár; az olvashatatlan
állomány terminális `empty` a metaadatban rögzített hibával; a Tesseract
hiánya viszont konfigurációs hiba: a futás átírt sor nélkül szakad meg —
végponton 503 —, és az érintett dokumentumok később újra sorra kerülnek;
futtatás a `POST /archive/ocr/run` végponton, az éjszakai feladat a kinyerés
után ezt is futtatja; idempotens migráció a `db/migrations/4.3_ocr.sql`
alatt). A **4.4 — NLP-feldolgozás** is kész (a kinyert tartalmakhoz kulcsszó,
entitás és téma társul az `archive_documents` JSONB oszlopaiban: súlyozott
kulcsszavak KeyBERT-tel — a 2.3-as többnyelvű embedding-modellre építve —,
névelemek a huspacy magyar modelljével — `hu_core_news_md`, az API-image
része —, témák BERTopic-kal; a kulcsszó+entitás dokumentumonként idempotens
menet — `nlp_at` jelzővel, egy rossz dokumentum csak naplózódik és később
újra próbálkozik —, a téma viszont korpusz-szintű: a témamodell minden
futáskor a teljes szövegállományon illeszkedik újra fix seeddel, kis
korpuszhoz igazított UMAP/HDBSCAN paraméterekkel, a `NLP_TOPIC_MIN_DOCS`
küszöb alatt kimarad, a kívülálló dokumentum témája NULL; a hiányzó modell
503, átírt sor nélkül; futtatás a `POST /archive/nlp/run` végponton, az
éjszakai menet immár letöltés → kinyerés → OCR → NLP; az annotációk a
`GET /archive/documents/{id}` válaszában; idempotens migráció a
`db/migrations/4.4_nlp.sql` alatt). A **4.5 — Metaadat + indexelés** is kész
(az archivált tartalmak ugyanúgy kereshetők, mint a katalógus: az
`archive_index.py` az AI-metaadatot — trafilatura-mezők + NLP-annotációk —
Dublin Core JSONB-vé képezi le a MARC-import formátumával megegyezően —
kulcsszavak + témaszavak → subject, hely-entitások → coverage —, és a 2.3-as
embedding-pipeline modelljével a katalóguséval azonos vektortérbe embeddingeli
a dokumentumokat, HNSW koszinusz-indexszel; a teljes szöveges kereséshez
generált, súlyozott `search_vector` készül — cím > szöveg — a 2.1-es
`hungarian_unaccent` konfigurációval, GIN indexszel; az indexelés idempotens
és az NLP-annotálás után automatikusan újraindexel — `nlp_at > indexed_at` —;
a modell hiánya 503, a már indexelt sorok érintetlenek; futtatás a
`POST /archive/index/run` végponton, az éjszakai menet immár letöltés →
kinyerés → OCR → NLP → indexelés; keresés a `GET /archive/search` — FTS,
rangsorral — és a `GET /archive/search/semantic` — koszinusz-score —
végpontokon, `CATALOG_READ` joggal; idempotens migráció a
`db/migrations/4.5_archive_index.sql` alatt).

Ezzel a **4. fázis lezárult**: a **4.6 — Különgyűjteményi keresőfelület** is
kész (a webes felület `/archive` útvonalán a kutató **természetes nyelven,
szemantikusan** keres az archívumban — az alapmód a szemantikus, a teljes
szöveges mód kiegészítő; a találatok hasonlósági százalékkal, az
embedding-modell kiesése barátságos jelzéssel — nem hibaként — jelenik meg; a
dokumentum-nézet a kinyert szöveget a pipeline összes hozzá társított
metaadatával mutatja: kulcsszó- és téma-címkék, névelemek, Dublin Core
táblázat, link az eredeti URL-re; a `GET /archive/documents/{id}` a
keresésekkel azonos `CATALOG_READ` jogra került, hogy a kutató a találatot
meg is nyithassa — a dokumentum-lista admin-nézet marad `USER_MANAGE`
joggal; i18n kulcsok en/hu/fr/de nyelven, kulcs-paritás ellenőrizve).
**A teljes feladatlista elkészült.**

A többnyelvű felület (EN alap + HU/FR/DE) az *Átfogó elvek* közt szerepel, és az
**1.9 — webes frontend** részben valósul meg; az i18n erőforrás-struktúra előkészítve
a `frontend/i18n/locales/` alatt.
