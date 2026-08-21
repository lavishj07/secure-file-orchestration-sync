FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md LICENSE ./
COPY server ./server
COPY shared ./shared
COPY database ./database
COPY scripts ./scripts
COPY alembic.ini ./

RUN pip install --no-cache-dir .

EXPOSE 8443
CMD ["python", "-m", "server"]
