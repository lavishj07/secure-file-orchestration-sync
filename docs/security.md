# Security

## Passwords

Argon2id (`time_cost=3`, `memory_cost=65536`, `parallelism=2`). SHA-256 is used for **tokens and files**, never for password storage. Passwords are not logged.

## Sessions

`secrets.token_urlsafe(32)` is sent once. The database stores SHA-256(token). Logout and password change revoke rows. Idle expiry extends `expires_at` on use.

## TLS

`scripts/generate_certificate.py` writes a self-signed cert for localhost. Production must use a CA-issued certificate. `ALLOW_INSECURE_HTTP` is an explicit escape hatch for tests.

## Encryption at rest

AES-256-GCM, 12-byte random nonce per 1 MiB frame, AAD = content hash || frame index. Key: 32-byte value in `ENCRYPTION_KEY` (base64). Rotation: decrypt with the old key, re-encrypt with the new key, then cut over (not automated in this version).

If the key is leaked, all blobs are readable. The key is as sensitive as the data.

## Deduplication privacy

Blobs are keyed by plaintext SHA-256. The server can tell two users stored the same bytes. Do not use this design for highly sensitive cross-tenant confidentiality without per-user keys (which would disable cheap dedup).

## Path traversal

`shared.utils.paths` rejects `..`, nulls, drive letters, and `//`. Storage keys are random hex, never user strings.

## File handling

Uploads are never executed. Previews are bytes displayed as text/image metadata. Size, depth, count, and quota limits are enforced server-side.

## Rate limiting

In-memory sliding windows per IP for login, API, upload init, download, and WebSockets. Multi-instance deployments need Redis.

## Audit

Security events go to `audit_logs` without secrets. Files `logs/application.log`, `security.log`, and `transfer.log` are reserved for operators.
