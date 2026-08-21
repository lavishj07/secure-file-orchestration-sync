# Architecture

## Why client-server?

The desktop client is untrusted. Authorization, quotas, encryption keys, and audit must live on a server the operator controls. Multiple devices can share one vault without embedding the data plane in a peer-to-peer mesh (which would complicate TLS, identity, and conflict handling for this project’s scope).

## Why FastAPI and asyncio?

File APIs are request/response with long-running transfers. FastAPI gives typed Pydantic models, OpenAPI, and native WebSockets. `asyncio` keeps many connections cheap. Hashing, encryption, and disk I/O run in `asyncio.to_thread` so the event loop is not blocked on large files.

## Why WebSockets?

Listing files on a timer works, but live `FILE_UPDATED` events avoid stale explorers when a second session uploads. The hub maps `user_id → sockets` and never broadcasts another user’s events.

## Why chunked uploads?

A 100 MB PUT in one body fails painfully on flaky networks. Chunks have indexes and SHA-256 checksums. Resume asks the server which indexes exist and sends only the missing ones.

## Why hashing?

SHA-256 is the content identity for integrity, dedup, and sync compare. It is **not** used for passwords.

## Why encryption at rest?

TLS protects data on the wire. Disk, backups, and stolen volumes still see ciphertext. AES-256-GCM provides confidentiality and authenticity per frame. The key is `ENCRYPTION_KEY` in the environment, not in source.

## Why database metadata?

The filesystem is a blob store. Names, versions, owners, and audit need indexes and transactions. SQLite is the default; models avoid SQLite-only types so PostgreSQL is a URL change plus Alembic.

## Why background workers?

A bounded `asyncio.Queue` worker pool is in place for future encryption/cleanup jobs. Completing an upload currently hashes and encrypts inline with `to_thread` so tests and the first deployment stay simple. The queue exists to show how you would move that work off the request path.

## Why RBAC?

`USER` may only touch rows with `owner_id == current_user`. `ADMIN` manages users, config, and audit. File bytes are still owner-scoped; admins do not get a “read everyone’s vault” API in this build.

## Why versioning?

Overwrites create a new `FileVersion` pointing at a blob. Restore copies an old blob pointer forward as a new version rather than deleting history immediately. Retention trims old versions and decrements blob ref-counts.

## How synchronization works

The client sends `{path, hash, size, modified_at}`. The server classifies:

- `LOCAL_ONLY` — no remote row
- `REMOTE_ONLY` — not in the client list
- `UNCHANGED` — hashes match
- `CONFLICT` — both exist, hashes differ

There is no silent last-write-wins. Resolution is `keep_local`, `keep_remote`, `save_both`, or `rename` (the client then uploads/downloads accordingly).

## Failures

Permanent errors (auth, path, quota, checksum) are not retried. Transient HTTP can be retried by the client with backoff. Transfers store a bitmap of chunks so a crash does not restart at 0%.

## Scaling later

```text
Load balancer
  → API replicas (sticky WS or shared pub/sub)
  → PostgreSQL
  → Object storage for blobs
  → Redis for rate limits and WS fan-out
```

Today: in-memory rate limiter and WS hub, local disk blobs, SQLite. Those three would need to move first.
