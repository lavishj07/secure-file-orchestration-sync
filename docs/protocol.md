# Protocol

Base path: `/api/v1`. Authenticated routes send `Authorization: Bearer <token>` and optional `X-Request-ID`.

Errors:

```json
{ "error_code": "FILE_NOT_FOUND", "message": "Requested file does not exist.", "request_id": "..." }
```

## Auth

| Method | Path | Body |
| --- | --- | --- |
| POST | `/auth/register` | username, email, password, accept_terms |
| POST | `/auth/login` | username, password, remember |
| POST | `/auth/logout` | |
| GET | `/auth/me` | |
| POST | `/auth/password` | current_password, new_password |
| GET | `/auth/sessions` | |
| POST | `/auth/sessions/revoke-others` | |

Login response: `{ token, expires_at, role, username, user_id }`.

## Files

`GET /files?path=/`, `POST /files/mkdir`, `PATCH /files/{id}`, `POST /files/{id}/move`, `POST /files/{id}/copy`, `DELETE /files/{id}`, `GET /files/search`, `GET /files/{id}/versions`, `POST /files/{id}/restore?version=`, `GET /files/{id}/preview`.

## Chunked upload

1. `POST /uploads/init` `{ path, size, chunk_size, content_hash? }`
2. Response `{ transfer_id, total_chunks, received_chunks, deduplicated }`
3. `PUT /uploads/{id}/chunks/{index}` raw body, header `X-Chunk-Checksum`
4. `POST /uploads/{id}/complete`
5. Resume: `GET /uploads/{id}` returns received indexes

If `deduplicated` is true, stop; the blob already existed.

## Download

`POST /downloads/init?file_id=&version=` then `GET /downloads/{id}/chunks/{index}` with `X-Chunk-Checksum` on the response.

## Sync

`GET /sync/manifest`, `POST /sync/compare` `{ entries: [{ path, hash, size, modified_at, version }] }`, `POST /sync/resolve`.

## WebSocket

`GET /api/v1/ws?token=...` (Upgrade). Client may send `ping`. Events:

`FILE_CREATED`, `FILE_UPDATED`, `FILE_DELETED`, `FILE_RENAMED`, `FILE_MOVED`, `SYNC_REQUIRED`, `SESSION_EXPIRED`, `SERVER_NOTIFICATION`, `PONG`.

Example:

```json
{ "type": "FILE_UPDATED", "payload": { "file_id": "...", "path": "/a.txt", "version": 4 } }
```

## Admin

`/admin/overview`, `/admin/users`, `/admin/users/{id}/active`, `/admin/audit`, `/admin/sessions`, `/admin/config`.
