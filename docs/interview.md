# Interview notes (matches this repo)

## 1. 30-second explanation

SFOS is a TLS-protected file vault. A FastAPI server stores metadata in SQLAlchemy and file bytes as AES-GCM blobs. A PySide6 client uploads in hashed chunks, resumes missing chunks, versions files, and flags sync conflicts instead of overwriting.

## 2. 2-minute explanation

Users authenticate with Argon2id; the browser-like desktop app holds an opaque session token. Every file lives at a **logical** path (`/docs/a.txt`) that is sanitized so `../` never hits the disk. Bytes are chunked, checksummed, optionally deduplicated by SHA-256, then encrypted with a server key from the environment. SQL rows track versions and blob reference counts. A second device sends its local hashes; if they disagree with the server, the API returns `CONFLICT` and the UI asks keep-local / keep-remote / save-both. WebSockets push `FILE_*` events. Admins see users, audit logs, and knobs for quota and lockout. Observability is `/health` and Prometheus `/metrics`.

## 3. Architecture

Client → TLS → API → auth/RBAC → file, transfer, sync, audit services → SQLite/Postgres-ready models + encrypted blob directory. Workers are an asyncio queue; heavy crypto uses threads.

## 4. Top 10 technical challenges

1. Resume without restarting a 63% upload (chunk bitmap).
2. Integrity of assembled files vs claimed hash.
3. Path traversal vs convenient folder trees.
4. Dedup vs encryption privacy.
5. Conflict detection without a full CRDT.
6. Not blocking asyncio on disk encrypt.
7. Session revocation vs JWT convenience.
8. Owner checks that do not leak existence to other users.
9. Qt UI that still talks HTTP/TLS/WS.
10. Making SQLite schema portable to PostgreSQL.

## 5. Top 10 interview questions

1. Why not last-write-wins? Silent data loss.
2. Why Argon2id not SHA-256? Passwords need a slow KDF.
3. Why GCM? Authenticated encryption, standard AEAD.
4. Where is the key? Environment, 32-byte base64.
5. How do you stop `../../etc/passwd`? Reject `..` before any join; store UUID blobs.
6. How does resume work? Server returns `received_chunks`.
7. What if two clients edit? `CONFLICT` + user choice.
8. How would you scale? Postgres, object storage, Redis limiter, WS pub/sub.
9. Why threads and asyncio? I/O vs CPU/disk.
10. What does `/metrics` show? Transfers, auth failures, bytes.

## 6. Security questions

Covered in `docs/security.md` and `docs/threat-model.md`. Key leak decrypts all blobs; TLS does not replace at-rest crypto; clients are not trusted.

## 7. Scalability questions

Single-node SQLite and in-memory rate limits. Next: shared database, blob object store, sticky or bus-backed WebSockets.

## 8. Concurrency questions

One transfer row per upload; chunk writes are per-index files. Completing an upload hashes then encrypts in a thread. The worker queue is bounded (`maxsize=64`) so producers wait rather than unbounded memory growth. Race on two completes of the same transfer is avoided by status checks (`completed` is not writable).

## 9. Trade-offs

- Dedup leaks cross-user identical content.
- Decrypt-to-staging for downloads uses disk; a streaming decrypt would be nicer.
- In-memory limiter does not work across replicas.
- Demo users exist only in development seed.

## 10. Future improvements

PostgreSQL compose service, Redis, S3-compatible blobs, real PDF raster preview, encrypted client-side keys, and automated key rotation.
