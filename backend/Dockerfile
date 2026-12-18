FROM python:3.12-slim-bookworm AS base

WORKDIR /app

# Configure shared Playwright browser path for both root and appuser
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# Install system dependencies for Playwright and PostgreSQL
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Create non-root app user and shared directories
RUN useradd -m -u 1000 appuser && \
    mkdir -p /app /opt/venv /ms-playwright /app/exports /app/assets/resumes && \
    chown -R appuser:appuser /app /opt/venv /ms-playwright /app/exports /app/assets/resumes && \
    chmod -R 777 /ms-playwright /app/exports /app/assets/resumes

FROM base AS development

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

USER appuser
RUN uv venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY --chown=appuser:appuser pyproject.toml ./
RUN uv pip install --no-cache -r pyproject.toml

# Install Playwright Chromium browser into shared /ms-playwright
RUN playwright install chromium

USER root
# Install browser system dependencies and set permissions
RUN playwright install-deps chromium && \
    mkdir -p /root/.cache && \
    ln -s /ms-playwright /root/.cache/ms-playwright && \
    chmod -R 777 /ms-playwright && \
    rm -rf /var/lib/apt/lists/*
USER appuser

COPY --chown=appuser:appuser . .

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV HOSTNAME="0.0.0.0"
ENV PORT=8000

EXPOSE 8000

CMD ["sh", "-c", "exec uvicorn main:app --host ${HOSTNAME:-0.0.0.0} --port ${PORT:-8000} --reload"]

FROM development AS production

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port 8000"]
