FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# GeoDjango / Postgres client deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gettext \
    gdal-bin \
    libgdal-dev \
    libgeos-dev \
    proj-bin \
    postgresql-client \
  && rm -rf /var/lib/apt/lists/*

COPY backend/requirements /app/backend/requirements
RUN pip install --no-cache-dir -r /app/backend/requirements/production.txt

# Local transcription of oral-heritage audio (ai-worker). Off by default: it is
# CPU-heavy and large. `docker compose build --build-arg WITH_TRANSCRIPTION=true`.
ARG WITH_TRANSCRIPTION=false
RUN if [ "$WITH_TRANSCRIPTION" = "true" ]; then \
      pip install --no-cache-dir -r /app/backend/requirements/ai-worker.txt; \
    fi

COPY backend /app/backend

COPY docker/backend/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

WORKDIR /app/backend

EXPOSE 8000

ENTRYPOINT ["/entrypoint.sh"]

