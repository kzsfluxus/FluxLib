"""RAG-chatbot logika (3.5) — visszakeresés-alapú válaszgenerálás.

A csővezeték: kérdés-embedding → releváns tudásbázis-darabok (3.4, pgvector)
→ helyi LLM válasz (3.3) → forráshivatkozás. Ez a modul a tiszta, DB/LLM
nélkül tesztelhető részeket tartalmazza: a relevancia-szűrést, a kontextus
összeállítását és a RAG-rendszerpromptot.

**Kontextuson kívüli kérdés elhárítása — két rétegben**

1. **Visszakeresési szint**: ha egyetlen darab sem éri el a
   ``RAG_MIN_SCORE`` hasonlósági küszöböt, az LLM-et meg sem hívjuk — a
   chatbot determinisztikus, fix válasszal (:data:`NO_COVERAGE_ANSWER`)
   hárít. Ez olcsó, gyors, és nem függ a modell jóindulatától.
2. **Prompt-szint**: ha van találat, a rendszerprompt köti a modellt a
   kontextushoz: csak abból válaszolhat, forrásjelöléssel, és ha a kontextus
   mégsem fedi a kérdést, ugyanazzal a fix mondattal hárít.
"""

import os

# A darab akkor számít fedezetnek, ha a koszinusz-hasonlósága eléri ezt.
RAG_MIN_SCORE = float(os.environ.get("RAG_MIN_SCORE", "0.35"))

# Ennyi legjobb darabot kérünk le a tudásbázisból a kontextushoz.
RAG_TOP_K = int(os.environ.get("RAG_TOP_K", "4"))

# A fix elhárító válasz — a visszakeresési és a prompt-szint ugyanazt használja.
NO_COVERAGE_ANSWER = (
    "Erre a kérdésre a könyvtári tudásbázis alapján nem tudok válaszolni. "
    "Kérdezzen a könyvtár szolgáltatásairól, szabályzatáról vagy nyitvatartásáról!"
)

RAG_SYSTEM_PROMPT = (
    "Te a FluxLib könyvtár asszisztense vagy. KIZÁRÓLAG a megadott, számozott "
    "kontextus-részletek alapján válaszolsz, tömören, a kérdés nyelvén. "
    "A válaszban hivatkozz a felhasznált részletek számára szögletes zárójelben, "
    "például: [1]. Ha a kontextus nem fedi a kérdést, pontosan ezt válaszold: "
    f"\"{NO_COVERAGE_ANSWER}\""
)


def relevant_chunks(rows, min_score: float = RAG_MIN_SCORE) -> list:
    """A hasonlósági küszöböt elérő darabok (a rangsor megtartásával)."""
    return [r for r in rows if float(r["score"]) >= min_score]


def chunk_label(row) -> str:
    """Emberi olvasható forrásjelölés egy darabhoz: cím, ha van, forrásfájllal."""
    title = row["title"]
    source = row["source"]
    return f"{title} — {source}" if title else source


def build_context(rows) -> str:
    """Számozott, forrásjelölt kontextus a promptba.

    A sorszám ([1], [2], …) a válaszbeli hivatkozás alapja — a végpont a
    forráslistát ugyanebben a sorrendben adja vissza.
    """
    blocks = [
        f"[{i}] ({chunk_label(row)})\n{row['content']}"
        for i, row in enumerate(rows, start=1)
    ]
    return "\n\n".join(blocks)
