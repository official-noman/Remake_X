# Stage 1: Builder
FROM python:3.11-slim AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /install
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# Stage 2: Runtime
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 appuser

COPY --from=builder /install /usr/local

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PORT=8000

COPY --chown=appuser:appuser . /app/

# Collect static files at build time (served by WhiteNoise).
# A throwaway key is used only for this step.
RUN SECRET_KEY=build-only-collectstatic DEBUG=False \
    python manage.py collectstatic --no-input \
    && mkdir -p /app/media \
    && chown -R appuser:appuser /app/staticfiles /app/media

# appuser must own /app itself so SQLite can create db.sqlite3 (and its
# journal files) there; COPY --chown doesn't change the /app dir's owner.
RUN chown appuser:appuser /app && chmod +x /app/start.sh

USER appuser

EXPOSE 8000

# Single ASGI process: serves HTTP + WebSockets on $PORT
CMD ["/app/start.sh"]
