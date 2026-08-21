# Threat model

Assumptions: the server process and `ENCRYPTION_KEY` are trusted; the client and network are not.

## Man-in-the-middle

- **Impact:** Credential and file theft in transit.
- **Mitigation:** TLS; clients should verify the certificate. Dev mode can pin the generated PEM.
- **Residual:** Users who disable verification.

## Credential theft

- **Impact:** Account takeover.
- **Mitigation:** Argon2id, lockout, session hashing, revoke-other-sessions, password change invalidates sessions.
- **Residual:** Stolen live token until expiry/revocation; phishing.

## Brute-force login

- **Impact:** Password guessing.
- **Mitigation:** Rate limit + failed-attempt lockout.
- **Residual:** Distributed low-and-slow guessing; weak user passwords.

## Path traversal

- **Impact:** Read/write outside a user’s tree or host files.
- **Mitigation:** Canonical logical paths; UUID blob names; automated tests.
- **Residual:** Bugs in a future API that concatenates paths.

## Unauthorized file access

- **Impact:** Horizontal privilege escalation.
- **Mitigation:** Every file load checks `owner_id`. Missing/foreign ids return `FILE_NOT_FOUND` (no oracle).
- **Residual:** Admin metadata APIs still see usernames and storage totals.

## Malicious filenames

- **Impact:** XSS in logs/UI, tool confusion.
- **Mitigation:** Reject separators and control characters; UI treats names as text.
- **Residual:** Homoglyph names.

## Corrupted transfers

- **Impact:** Silent data corruption.
- **Mitigation:** Chunk SHA-256, full-file hash, reject on mismatch, audit `INTEGRITY_FAILURE`.
- **Residual:** Bit flips after a successful complete (at-rest GCM detects on decrypt).

## Replay

- **Impact:** Replaying login or chunk requests.
- **Mitigation:** TLS; session tokens; completed transfers are not writable.
- **Residual:** Replay of a live token on TLS-stripped networks.

## Session theft

- **Impact:** Act as the user.
- **Mitigation:** HTTPS, hashed storage, logout, timeout.
- **Residual:** Malware on the client host.

## Privilege escalation

- **Impact:** User becomes admin or reads another vault.
- **Mitigation:** Role stored server-side; admin routes call `require_role`.
- **Residual:** Compromised admin account.

## Denial of service

- **Impact:** Exhaust CPU, disk, or FDs.
- **Mitigation:** Size quotas, concurrent transfer caps, rate limits, bounded worker queue.
- **Residual:** In-memory limiter is per-process; no global admission control.

## Compromised client

- **Impact:** Plaintext files, token theft, malicious uploads.
- **Mitigation:** Server still enforces authz and size; encryption-at-rest does not protect against a malicious owner client.
- **Residual:** Inherent: the user’s machine sees plaintext.

## Compromised encryption key

- **Impact:** All blobs decryptable.
- **Mitigation:** Env/secret manager; document rotation.
- **Residual:** No split keys / HSM in this version.
