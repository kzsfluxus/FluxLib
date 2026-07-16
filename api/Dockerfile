FROM python:3.12-slim

WORKDIR /app

# OCR (4.3): Tesseract bináris + magyar nyelvi csomag. Az API nélküle is
# elindul (az OCR-végpont 503-mal jelzi a hiányát), de a képi anyagok
# szövegesítéséhez kell.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-hun \
    && rm -rf /var/lib/apt/lists/*

# Függőségek külön rétegben — gyorsabb újraépítés kódváltozáskor.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# NLP (4.4): a huspacy magyar spaCy-modell az image részévé válik (futásidőben
# nem pip-elhető). Heads-up: ~100+ MB — az image tovább hízik (a torch mellett).
RUN python -c "import huspacy; huspacy.download('hu_core_news_md')"

COPY . .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
