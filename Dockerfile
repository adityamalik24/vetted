# --- build the React frontend
FROM node:22-slim AS web
WORKDIR /web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# --- Python API + OCR
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY data ./data
# read every document once at build time; the first start copies these results instead of running OCR.
# The build has no database server, so it works in a throwaway SQLite file, removed afterwards.
RUN VETTED_DATA_DIR=/app/data VETTED_STATE_DIR=/app/ocr-seed python -m app.prewarm && rm -f /app/ocr-seed/vetted.db*
COPY --from=web /web/dist ./web/dist
ENV VETTED_DATA_DIR=/app/data VETTED_STATE_DIR=/state VETTED_WEB_DIST=/app/web/dist \
    VETTED_OCR_SEED=/app/ocr-seed/ocr_cache.json PORT=8080
EXPOSE 8080
# the container is healthy only while the API, its database, its run workers and OCR all work (see /api/health)
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8080\")}/api/health', timeout=4)"
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
