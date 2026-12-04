# Secure File Orchestration & Synchronization System

SFOS is a client-server vault for managing, transferring, and synchronizing files over TLS. Metadata lives in a relational database. File bytes are stored as AES-256-GCM ciphertext.

There are two clients:

* **Web vault** (`web/`) — Next.js app with a modern dashboard, deployable on **Vercel**
* **Desktop client** (`client/`) — PySide6 for local TLS development

This repository is intended as an interview-ready systems project: networking, security, concurrency, and a real GUI — not a toy CRUD app.

## Architecture

```mermaid
graph TD
    Web["Next.js web vault"] -->|HTTPS| NodeAPI["Vercel Node API routes"]
    Client["PySide6 desktop client"] -->|TLS 1.2+/1.3| API["FastAPI + Uvicorn"]
    Web --> NodeAPI
    NodeAPI --> EncWeb["AES-GCM blobs"]
    API --> Auth["Argon2id sessions + RBAC"]
    API --> Files["File / version / search services"]
    API --> Transfers["Chunked upload/download"]
    API --> Sync["Sync compare + conflicts"]
    API --> WS["WebSocket hub"]
    Auth --> DB["SQLAlchemy (SQLite / PostgreSQL-ready)"]
    Files --> DB
    Transfers --> Blobs["Encrypted blob store"]
    Files --> Blobs
    API --> Audit["Audit + structured logs"]
    API --> Metrics["Prometheus /metrics"]
```

## Features

- Register / login, session timeout, lockout, RBAC (`admin` / `user`)
- Browse, search, mkdir, rename, move, copy, delete
- Chunked, resumable, checksummed uploads and downloads
- AES-256-GCM encryption at rest, SHA-256 integrity
- Content-hash deduplication of blobs
- File versioning with restore
- Sync comparison and explicit conflict resolution
- WebSocket live events
- Admin users, audit log, limits, health, metrics
- Dark/light desktop UI with explorer, transfers, sync, admin

## Security model (short)

| Control | Implementation |
| --- | --- |
| Transport | TLS on the server; client verifies certs (dev can trust the self-signed cert) |
| Passwords | Argon2id, never logged |
| Sessions | Opaque tokens; only SHA-256 hashes stored |
| Authorization | Owner checks on every file id; admins cannot skip via client flags |
| Paths | Logical POSIX paths only; `..`, drives, and nulls rejected |
| At rest | AES-256-GCM frames; key from `ENCRYPTION_KEY` |
| Integrity | Per-chunk and full-file SHA-256 |

See [docs/security.md](docs/security.md) and [docs/threat-model.md](docs/threat-model.md).

## Technology stack

Python 3.12+, FastAPI, Uvicorn, Pydantic, SQLAlchemy, Alembic, Argon2, cryptography, Prometheus client, PySide6, Next.js 14, Tailwind CSS, pytest, Docker, GitHub Actions, Vercel.

## Project structure

```text
web/        Next.js vault UI + Vercel API (auth, files, chunks, sync, admin)
client/     desktop GUI, HTTP/WS client, local sync index
server/     FastAPI API, auth, services, storage, workers, metrics
shared/     protocol constants, schemas, path rules
database/   Alembic migrations
tests/      unit, integration, security
docs/       architecture, protocol, threat model, interview notes
scripts/    certs, admin user, dev bootstrap
```

## Installation

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python scripts/development_setup.py
```

`development_setup.py` writes `.env` with a random `ENCRYPTION_KEY` and a self-signed certificate. **Demo passwords are development-only.**

## Configuration

Copy `.env.example` to `.env`. Never commit `.env`. Required:

- `DATABASE_URL`
- `ENCRYPTION_KEY` (32 bytes, base64)
- `TLS_CERT` / `TLS_KEY` when `TLS_ENABLED=true`

## Web app (recommended UI)

```bash
cd web
npm install
npm run dev
```

Open http://localhost:3000 — landing page, sign-in, and the vault.

## Deploy on Vercel

1. Import this GitHub repository into Vercel.
2. Set **Root Directory** to `web`.
3. Framework Preset: Next.js (auto).
4. Optional env: `ENCRYPTION_KEY` (32-byte base64). Generate with  
   `python -c "import os,base64; print(base64.b64encode(os.urandom(32)).decode())"`
5. Deploy.

Hobby/serverless notes: blob metadata lives in a JSON store (`/tmp` on Vercel). Cold starts reset in-memory state unless the tmp file survives. For a durable production vault, point a FastAPI replica at PostgreSQL + object storage; the web UI protocol stays the same (`/api/v1/...`).

## Running the Python server + desktop client

```bash
python -m server
python -m client
```

Development-only accounts (created when `APP_ENV=development` and the database is empty):

- `admin` / `AdminDemo!234`
- `demo` / `UserDemo!2345`

Production: disable public demo seed (`APP_ENV=production`) and run `python scripts/create_admin.py`.

## Docker

```bash
python scripts/development_setup.py
docker compose up --build
```

The compose file mounts `./certs` and `./data`. Use a trusted certificate in real deployments.

## Testing

```bash
pytest
ruff check .
ruff format --check .
```

## API documentation

With the server running, open `/docs` (OpenAPI) or read [docs/protocol.md](docs/protocol.md).

Health: `GET /health`, `GET /ready`, `GET /metrics`.

## Screenshots

Run the desktop client and capture the login, dashboard, and explorer screens into `assets/`. The UI is a sidebar + card layout with connection state (`CONNECTED` / `RECONNECTING` / `OFFLINE`).

## Design decisions

- **TCP + TLS, not a custom binary protocol** — HTTP/1.1 and WebSockets are inspectable, proxy-friendly, and enough for this scale.
- **Opaque sessions instead of JWT as the primary credential** — revocation is a database flag, not a waiting-out expiry.
- **Logical paths vs storage keys** — user paths never become filesystem paths; blobs are UUID files.
- **Dedup before encrypt** — one ciphertext per content hash using a server key. This leaks cross-user sameness to the server; documented in the threat model.
- **Conflicts are explicit** — differing hashes are `CONFLICT`, never last-write-wins.

## Future improvements

Horizontal API replicas, Redis rate limits, object storage, streaming GUI previews without full decrypt-to-staging, and PostgreSQL in compose for production-like deploys.

## License

MIT
