# CrowdShield AI Backend Runtime (shared cleanly by FastAPI v2, Alembic, Celery worker & Flask legacy)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PRIVATE_UPLOAD_DIR=/var/lib/crowdshield/private_uploads

WORKDIR /app

# Install PostgreSQL client runtime & Tesseract OCR so scanned PNG/JPEG verification works in containers
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Create non-root runtime user and isolated private document directory (never web-served)
RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /var/lib/crowdshield/private_uploads \
    && chown -R appuser:appuser /app /var/lib/crowdshield

USER appuser

EXPOSE 8000 5000

CMD ["uvicorn", "fastapi_app.main:app", "--host", "0.0.0.0", "--port", "8000"]
