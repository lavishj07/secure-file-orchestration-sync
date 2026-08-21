# Multi-stage Dockerfile for SFOS Server
FROM python:3.12-slim AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
# Create dummy packages to build dependencies
RUN mkdir -p server client shared \
    && touch server/__init__.py client/__init__.py shared/__init__.py

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir .

FROM python:3.12-slim AS runner

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Add non-root user
RUN groupadd -r sfos && useradd -r -g sfos sfos \
    && mkdir -p /app/data /app/logs /app/certs \
    && chown -R sfos:sfos /app

# Copy python packages and bin scripts
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

COPY . .

# Ensure entrypoint is executable and owned by sfos
RUN chmod +x entrypoint.sh && chown sfos:sfos entrypoint.sh

USER sfos

EXPOSE 8000

ENV APP_ENV=production \
    PYTHONUNBUFFERED=1 \
    PORT=8000

ENTRYPOINT ["/app/entrypoint.sh"]
