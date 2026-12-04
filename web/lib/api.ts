import { NextRequest, NextResponse } from "next/server";
import {
  canonicalizeLogicalPath,
  joinLogical,
  parentLogicalPath,
  PathError,
  splitName,
} from "./paths";
import {
  decryptBytes,
  detectMime,
  digestEquals,
  encryptBytes,
  hashPassword,
  newToken,
  passwordStrength,
  sha256Hex,
  verifyPassword,
} from "./crypto";
import {
  Audit,
  FileRec,
  hashToken,
  id,
  iso,
  loadDb,
  publicUser,
  saveDb,
  Session,
  Transfer,
  User,
} from "./store";

class ApiError extends Error {
  constructor(
    public error_code: string,
    message: string,
    public status = 400,
  ) {
    super(message);
  }
}

function json(data: unknown, status = 200) {
  return NextResponse.json(data, { status });
}

function fail(err: ApiError, requestId: string) {
  return json({ error_code: err.error_code, message: err.message, request_id: requestId }, err.status);
}

function bearer(req: NextRequest): string | null {
  const h = req.headers.get("authorization") || "";
  if (!h.toLowerCase().startsWith("bearer ")) return null;
  return h.slice(7).trim();
}

async function current(req: NextRequest): Promise<{ user: User; session: Session }> {
  const db = await loadDb();
  const token = bearer(req);
  if (!token) throw new ApiError("UNAUTHORIZED", "Missing session token.", 401);
  const session = db.sessions.find((s) => s.token_hash === hashToken(token) && !s.revoked);
  if (!session || new Date(session.expires_at) <= new Date()) {
    throw new ApiError("SESSION_EXPIRED", "Session is invalid or expired.", 401);
  }
  const user = db.users.find((u) => u.id === session.user_id);
  if (!user || !user.is_active) throw new ApiError("UNAUTHORIZED", "Session is invalid or expired.", 401);
  session.last_seen_at = iso();
  const idle = new Date(Date.now() + 30 * 60 * 1000).toISOString();
  if (idle > session.expires_at) session.expires_at = idle;
  saveDb(db);
  return { user, session };
}

function audit(
  event: string,
  result: string,
  userId: string | null,
  resource: string | null,
  ip: string | null,
  metadata: Record<string, unknown> = {},
) {
  const row: Audit = {
    id: id(),
    created_at: iso(),
    user_id: userId,
    event,
    result,
    resource,
    ip_address: ip,
    metadata,
  };
  return row;
}

function ipOf(req: NextRequest): string {
  return (req.headers.get("x-forwarded-for") || "").split(",")[0].trim() || "unknown";
}

function node(file: FileRec) {
  return { ...file };
}

function transferView(t: Transfer) {
  return {
    id: t.id,
    direction: t.direction,
    status: t.status,
    filename: t.filename,
    logical_path: t.logical_path,
    bytes_total: t.bytes_total,
    bytes_done: t.bytes_done,
    total_chunks: t.total_chunks,
    received_chunks: t.received.map((ok, i) => (ok ? i : -1)).filter((i) => i >= 0),
    error: t.error,
  };
}

function ownedFile(user: User, fileId: string, files: FileRec[]): FileRec {
  const item = files.find((f) => f.id === fileId && f.owner_id === user.id);
  if (!item) throw new ApiError("FILE_NOT_FOUND", "Requested file does not exist.", 404);
  return item;
}

function ensureDir(user: User, path: string, files: FileRec[]): FileRec | null {
  const p = canonicalizeLogicalPath(path);
  if (p === "/") return null;
  const existing = files.find((f) => f.owner_id === user.id && f.logical_path === p);
  if (existing?.is_dir) return existing;
  if (existing && !existing.is_dir) throw new ApiError("CONFLICT", "Parent path is a file.", 409);
  const [parentPath, name] = splitName(p);
  const parent = ensureDir(user, parentPath, files);
  const rec: FileRec = {
    id: id(),
    owner_id: user.id,
    parent_id: parent?.id ?? null,
    name,
    logical_path: p,
    is_dir: true,
    size: 0,
    mime_type: null,
    content_hash: null,
    blob_id: null,
    version: 0,
    created_at: iso(),
    updated_at: iso(),
  };
  files.push(rec);
  return rec;
}

export async function handleApi(req: NextRequest, parts: string[]): Promise<Response> {
  const requestId = req.headers.get("x-request-id") || id();
  if (req.method === "OPTIONS") return new NextResponse(null, { status: 204 });
  const path = "/" + parts.join("/");
  try {
    const db = await loadDb();

    if (path === "/health" || parts[0] === "health") {
      return json({ status: "healthy", database: "healthy", storage: "healthy", workers: "healthy", version: "1.0.0" });
    }

    if (path === "/auth/register" && req.method === "POST") {
      const body = await req.json();
      if (!db.config.registration_enabled) {
        throw new ApiError("REGISTRATION_DISABLED", "Public registration is disabled.", 403);
      }
      if (!body.accept_terms) throw new ApiError("VALIDATION_ERROR", "You must accept the terms.", 400);
      if (passwordStrength(body.password || "") < 3) {
        throw new ApiError("VALIDATION_ERROR", "Password is too weak. Use mixed case, digits, and a symbol.", 400);
      }
      if (db.users.some((u) => u.username === body.username)) {
        throw new ApiError("CONFLICT", "Username is already taken.", 409);
      }
      if (db.users.some((u) => u.email === body.email)) {
        throw new ApiError("CONFLICT", "Email is already registered.", 409);
      }
      const t = iso();
      const user: User = {
        id: id(),
        username: body.username,
        email: body.email,
        password_hash: await hashPassword(body.password),
        role: "user",
        is_active: true,
        failed_logins: 0,
        locked_until: null,
        last_login_at: null,
        storage_used: 0,
        created_at: t,
        updated_at: t,
      };
      db.users.push(user);
      db.audit.push(audit("LOGIN_SUCCESS", "registered", user.id, null, ipOf(req)));
      saveDb(db);
      return json(publicUser(user));
    }

    if (path === "/auth/login" && req.method === "POST") {
      const body = await req.json();
      const user = db.users.find((u) => u.username === body.username);
      const threshold = db.config.login_attempt_threshold;
      if (user?.locked_until && new Date(user.locked_until) > new Date()) {
        db.audit.push(audit("ACCOUNT_LOCKED", "denied", user.id, null, ipOf(req)));
        saveDb(db);
        throw new ApiError("ACCOUNT_LOCKED", "Account is temporarily locked.", 423);
      }
      const ok = user ? await verifyPassword(body.password || "", user.password_hash) : false;
      if (!user || !ok) {
        db.metrics.auth_failures += 1;
        if (user) {
          user.failed_logins += 1;
          if (user.failed_logins >= threshold) {
            user.locked_until = new Date(Date.now() + 15 * 60 * 1000).toISOString();
            db.audit.push(audit("ACCOUNT_LOCKED", "locked", user.id, null, ipOf(req)));
          }
          db.audit.push(audit("LOGIN_FAILURE", "invalid_password", user.id, null, ipOf(req)));
        } else {
          db.audit.push(audit("LOGIN_FAILURE", "unknown_user", null, null, ipOf(req)));
        }
        saveDb(db);
        throw new ApiError("UNAUTHORIZED", "Invalid username or password.", 401);
      }
      if (!user.is_active) throw new ApiError("FORBIDDEN", "Account is disabled.", 403);
      user.failed_logins = 0;
      user.locked_until = null;
      user.last_login_at = iso();
      let minutes = db.config.session_timeout_minutes;
      if (body.remember) minutes = Math.max(minutes, 60 * 24 * 14);
      const token = newToken();
      const session: Session = {
        id: id(),
        user_id: user.id,
        token_hash: hashToken(token),
        created_at: iso(),
        last_seen_at: iso(),
        expires_at: new Date(Date.now() + minutes * 60 * 1000).toISOString(),
        ip_address: ipOf(req),
        user_agent: (req.headers.get("user-agent") || "").slice(0, 255),
        revoked: false,
      };
      db.sessions.push(session);
      db.audit.push(audit("LOGIN_SUCCESS", "ok", user.id, null, ipOf(req)));
      saveDb(db);
      return json({
        token,
        expires_at: session.expires_at,
        role: user.role,
        username: user.username,
        user_id: user.id,
      });
    }

    const authd = await current(req);
    const { user, session } = authd;

    if (path === "/auth/logout" && req.method === "POST") {
      session.revoked = true;
      db.audit.push(audit("LOGOUT", "ok", user.id, null, ipOf(req)));
      saveDb(db);
      return json({ status: "ok" });
    }
    if (path === "/auth/me" && req.method === "GET") return json(publicUser(user));
    if (path === "/auth/password" && req.method === "POST") {
      const body = await req.json();
      if (!(await verifyPassword(body.current_password || "", user.password_hash))) {
        throw new ApiError("UNAUTHORIZED", "Current password is incorrect.", 401);
      }
      if (passwordStrength(body.new_password || "") < 3) {
        throw new ApiError("VALIDATION_ERROR", "New password is too weak.", 400);
      }
      user.password_hash = await hashPassword(body.new_password);
      db.sessions.filter((s) => s.user_id === user.id).forEach((s) => (s.revoked = true));
      db.audit.push(audit("PASSWORD_CHANGE", "ok", user.id, null, ipOf(req)));
      saveDb(db);
      return json({ status: "ok" });
    }
    if (path === "/auth/sessions" && req.method === "GET") {
      return json(
        db.sessions
          .filter((s) => s.user_id === user.id && !s.revoked)
          .map((s) => ({
            id: s.id,
            created_at: s.created_at,
            last_seen_at: s.last_seen_at,
            expires_at: s.expires_at,
            ip_address: s.ip_address,
            user_agent: s.user_agent,
            current: s.id === session.id,
          })),
      );
    }
    if (path === "/auth/sessions/revoke-others" && req.method === "POST") {
      let revoked = 0;
      db.sessions.forEach((s) => {
        if (s.user_id === user.id && s.id !== session.id && !s.revoked) {
          s.revoked = true;
          revoked += 1;
        }
      });
      saveDb(db);
      return json({ revoked });
    }

    if (path === "/files" && req.method === "GET") {
      const qpath = canonicalizeLogicalPath(req.nextUrl.searchParams.get("path") || "/");
      let parentId: string | null = null;
      if (qpath !== "/") {
        const parent = db.files.find((f) => f.owner_id === user.id && f.logical_path === qpath && f.is_dir);
        if (!parent) throw new ApiError("FILE_NOT_FOUND", "Directory does not exist.", 404);
        parentId = parent.id;
      }
      const kids = db.files
        .filter((f) => f.owner_id === user.id && f.parent_id === parentId)
        .sort((a, b) => Number(b.is_dir) - Number(a.is_dir) || a.name.localeCompare(b.name));
      return json(kids.map(node));
    }

    if (path === "/files/mkdir" && req.method === "POST") {
      const body = await req.json();
      const p = canonicalizeLogicalPath(body.path);
      if (p === "/") throw new ApiError("PATH_INVALID", "Cannot create the root directory.", 400);
      if (db.files.some((f) => f.owner_id === user.id && f.logical_path === p)) {
        throw new ApiError("CONFLICT", "A file or folder already exists at this path.", 409);
      }
      const [parentPath, name] = splitName(p);
      const parent = ensureDir(user, parentPath, db.files);
      const rec: FileRec = {
        id: id(),
        owner_id: user.id,
        parent_id: parent?.id ?? null,
        name,
        logical_path: p,
        is_dir: true,
        size: 0,
        mime_type: null,
        content_hash: null,
        blob_id: null,
        version: 0,
        created_at: iso(),
        updated_at: iso(),
      };
      db.files.push(rec);
      db.audit.push(audit("MKDIR", "ok", user.id, p, ipOf(req)));
      saveDb(db);
      return json(node(rec));
    }

    if (path === "/files/search" && req.method === "GET") {
      const q = (req.nextUrl.searchParams.get("q") || "").toLowerCase();
      const ext = req.nextUrl.searchParams.get("extension");
      const directory = req.nextUrl.searchParams.get("directory");
      let rows = db.files.filter((f) => f.owner_id === user.id && !f.is_dir);
      if (q) rows = rows.filter((f) => f.name.toLowerCase().includes(q));
      if (ext) rows = rows.filter((f) => f.name.toLowerCase().endsWith(ext.startsWith(".") ? ext : `.${ext}`));
      if (directory) {
        const prefix = canonicalizeLogicalPath(directory).replace(/\/$/, "") + "/";
        rows = rows.filter((f) => f.logical_path.startsWith(prefix));
      }
      return json(rows.slice(0, 100).map(node));
    }

    const fileIdMatch = path.match(/^\/files\/([^/]+)(?:\/(move|copy|versions|restore|preview))?$/);
    if (fileIdMatch && fileIdMatch[1] !== "mkdir" && fileIdMatch[1] !== "search") {
      const fileId = fileIdMatch[1];
      const extra = fileIdMatch[2];
      const item = ownedFile(user, fileId, db.files);
      if (!extra && req.method === "GET") return json(node(item));
      if (!extra && req.method === "PATCH") {
        const body = await req.json();
        const newPath = joinLogical(parentLogicalPath(item.logical_path), body.name);
        if (db.files.some((f) => f.owner_id === user.id && f.logical_path === newPath)) {
          throw new ApiError("CONFLICT", "Target name already exists.", 409);
        }
        const old = item.logical_path;
        relocate(user, item, newPath, body.name, db.files);
        db.audit.push(audit("FILE_RENAME", "ok", user.id, newPath, ipOf(req), { from: old }));
        saveDb(db);
        return json(node(item));
      }
      if (!extra && req.method === "DELETE") {
        const prefix = item.logical_path;
        const toRemove = db.files.filter(
          (f) => f.owner_id === user.id && (f.logical_path === prefix || f.logical_path.startsWith(prefix + "/")),
        );
        for (const nodeRec of toRemove) {
          if (nodeRec.blob_id) {
            const blob = db.blobs.find((b) => b.id === nodeRec.blob_id);
            if (blob) blob.ref_count = Math.max(0, blob.ref_count - 1);
            user.storage_used = Math.max(0, user.storage_used - nodeRec.size);
          }
        }
        db.files = db.files.filter((f) => !toRemove.includes(f));
        db.audit.push(audit("FILE_DELETE", "ok", user.id, prefix, ipOf(req)));
        saveDb(db);
        return json({ status: "ok" });
      }
      if (extra === "move" && req.method === "POST") {
        const body = await req.json();
        const dest = canonicalizeLogicalPath(body.destination_dir);
        const newPath = joinLogical(dest, item.name);
        if (item.is_dir && (newPath === item.logical_path || newPath.startsWith(item.logical_path + "/"))) {
          throw new ApiError("PATH_INVALID", "Cannot move a folder into itself.", 400);
        }
        if (db.files.some((f) => f.owner_id === user.id && f.logical_path === newPath)) {
          throw new ApiError("CONFLICT", "Target already exists.", 409);
        }
        ensureDir(user, dest, db.files);
        const old = item.logical_path;
        relocate(user, item, newPath, item.name, db.files);
        db.audit.push(audit("FILE_MOVE", "ok", user.id, newPath, ipOf(req), { from: old }));
        saveDb(db);
        return json(node(item));
      }
      if (extra === "copy" && req.method === "POST") {
        if (item.is_dir) throw new ApiError("VALIDATION_ERROR", "Copying directories is not supported.", 400);
        const body = await req.json();
        const dest = canonicalizeLogicalPath(body.destination_dir);
        const name = body.name || item.name;
        const newPath = joinLogical(dest, name);
        if (db.files.some((f) => f.owner_id === user.id && f.logical_path === newPath)) {
          throw new ApiError("CONFLICT", "Target already exists.", 409);
        }
        const parent = ensureDir(user, dest, db.files);
        const clone: FileRec = {
          ...item,
          id: id(),
          parent_id: parent?.id ?? null,
          name,
          logical_path: newPath,
          version: 1,
          created_at: iso(),
          updated_at: iso(),
        };
        db.files.push(clone);
        const blob = item.blob_id ? db.blobs.find((b) => b.id === item.blob_id) : null;
        if (blob) {
          blob.ref_count += 1;
          db.versions.push({
            id: id(),
            file_id: clone.id,
            blob_id: blob.id,
            version: 1,
            size: item.size,
            content_hash: item.content_hash || "",
            created_by: user.id,
            created_at: iso(),
          });
        }
        db.audit.push(audit("FILE_COPY", "ok", user.id, newPath, ipOf(req)));
        saveDb(db);
        return json(node(clone));
      }
      if (extra === "versions" && req.method === "GET") {
        return json(
          db.versions
            .filter((v) => v.file_id === item.id)
            .sort((a, b) => b.version - a.version)
            .map((v) => ({
              version: v.version,
              size: v.size,
              content_hash: v.content_hash,
              created_at: v.created_at,
              created_by: v.created_by,
            })),
        );
      }
      if (extra === "restore" && req.method === "POST") {
        const version = Number(req.nextUrl.searchParams.get("version"));
        const row = db.versions.find((v) => v.file_id === item.id && v.version === version);
        if (!row) throw new ApiError("NOT_FOUND", "Version does not exist.", 404);
        const oldBlob = item.blob_id;
        item.blob_id = row.blob_id;
        item.size = row.size;
        item.content_hash = row.content_hash;
        item.version += 1;
        item.updated_at = iso();
        const blob = db.blobs.find((b) => b.id === row.blob_id);
        if (blob) blob.ref_count += 1;
        db.versions.push({
          id: id(),
          file_id: item.id,
          blob_id: row.blob_id,
          version: item.version,
          size: row.size,
          content_hash: row.content_hash,
          created_by: user.id,
          created_at: iso(),
        });
        if (oldBlob) {
          const prev = db.blobs.find((b) => b.id === oldBlob);
          if (prev) prev.ref_count = Math.max(0, prev.ref_count - 1);
        }
        db.audit.push(audit("FILE_RESTORE", "ok", user.id, item.logical_path, ipOf(req), { version }));
        saveDb(db);
        return json(node(item));
      }
      if (extra === "preview" && req.method === "GET") {
        if (item.is_dir || !item.blob_id) throw new ApiError("FILE_NOT_FOUND", "Nothing to preview.", 404);
        if (item.size > 2 * 1024 * 1024) throw new ApiError("FILE_TOO_LARGE", "File is too large to preview.", 400);
        const blob = db.blobs.find((b) => b.id === item.blob_id);
        if (!blob) throw new ApiError("FILE_NOT_FOUND", "Blob is missing.", 404);
        const plain = decryptBytes(Buffer.from(blob.cipher_b64, "base64"), Buffer.from(item.content_hash || ""));
        const mime = item.mime_type || "application/octet-stream";
        return new NextResponse(plain, { headers: { "content-type": mime } });
      }
    }

    if (path === "/uploads/init" && req.method === "POST") {
      const body = await req.json();
      const p = canonicalizeLogicalPath(body.path);
      const size = Number(body.size || 0);
      if (size > db.config.max_file_size) throw new ApiError("FILE_TOO_LARGE", "File exceeds the configured size limit.", 400);
      if (user.storage_used + size > db.config.max_storage_per_user) {
        throw new ApiError("QUOTA_EXCEEDED", "Storage quota exceeded.", 400);
      }
      const chunkSize = Math.min(Math.max(Number(body.chunk_size || 1024 * 256), 64 * 1024), 1024 * 1024);
      const total = Math.max(1, Math.ceil(size / chunkSize) || 1);
      if (body.content_hash) {
        const existing = db.blobs.find((b) => b.content_hash === body.content_hash);
        if (existing) {
          existing.ref_count += 1;
          const rec = attachBlob(user, p, existing.id, size, body.content_hash, body.mime_type, db);
          db.audit.push(audit("FILE_UPLOAD", "deduplicated", user.id, p, ipOf(req)));
          db.metrics.uploads += 1;
          saveDb(db);
          return json({
            transfer_id: "dedup",
            chunk_size: chunkSize,
            total_chunks: 0,
            received_chunks: [],
            existing_file_id: rec.id,
            deduplicated: true,
          });
        }
      }
      const existingFile = db.files.find((f) => f.owner_id === user.id && f.logical_path === p);
      const t: Transfer = {
        id: id(),
        user_id: user.id,
        file_id: existingFile?.id ?? null,
        direction: "upload",
        status: "pending",
        filename: splitName(p)[1],
        logical_path: p,
        mime_type: body.mime_type || null,
        bytes_total: size,
        bytes_done: 0,
        chunk_size: chunkSize,
        total_chunks: total,
        received: Array(total).fill(false),
        chunks: {},
        expected_hash: body.content_hash || null,
        error: null,
        created_at: iso(),
        updated_at: iso(),
      };
      db.transfers.unshift(t);
      saveDb(db);
      return json({
        transfer_id: t.id,
        chunk_size: chunkSize,
        total_chunks: total,
        received_chunks: [],
        existing_file_id: existingFile?.id ?? null,
        deduplicated: false,
      });
    }

    const uploadGet = path.match(/^\/uploads\/([^/]+)$/);
    if (uploadGet && req.method === "GET") {
      const t = db.transfers.find((x) => x.id === uploadGet[1] && x.user_id === user.id);
      if (!t) throw new ApiError("TRANSFER_NOT_FOUND", "Transfer does not exist.", 404);
      return json({
        transfer_id: t.id,
        chunk_size: t.chunk_size,
        total_chunks: t.total_chunks,
        received_chunks: t.received.map((ok, i) => (ok ? i : -1)).filter((i) => i >= 0),
        existing_file_id: t.file_id,
        deduplicated: false,
      });
    }

    const chunkPut = path.match(/^\/uploads\/([^/]+)\/chunks\/(\d+)$/);
    if (chunkPut && req.method === "PUT") {
      const t = db.transfers.find((x) => x.id === chunkPut[1] && x.user_id === user.id);
      if (!t) throw new ApiError("TRANSFER_NOT_FOUND", "Transfer does not exist.", 404);
      if (t.status === "cancelled" || t.status === "completed") {
        throw new ApiError("CONFLICT", "Transfer is no longer writable.", 409);
      }
      const index = Number(chunkPut[2]);
      const data = Buffer.from(await req.arrayBuffer());
      if (index < 0 || index >= t.total_chunks) throw new ApiError("CHUNK_INVALID", "Chunk index is out of range.", 400);
      if (data.length > t.chunk_size) throw new ApiError("CHUNK_INVALID", "Chunk exceeds configured size.", 400);
      const checksum = req.headers.get("x-chunk-checksum");
      if (checksum && !digestEquals(sha256Hex(data), checksum)) {
        db.audit.push(audit("INTEGRITY_FAILURE", "chunk", user.id, t.logical_path, ipOf(req), { index }));
        saveDb(db);
        throw new ApiError("INTEGRITY_FAILURE", "Chunk checksum mismatch.", 400);
      }
      t.chunks[String(index)] = data.toString("base64");
      if (!t.received[index]) {
        t.received[index] = true;
        t.bytes_done += data.length;
      }
      t.status = "in_progress";
      t.updated_at = iso();
      saveDb(db);
      return json(transferView(t));
    }

    const uploadAction = path.match(/^\/uploads\/([^/]+)\/(complete|cancel)$/);
    if (uploadAction && req.method === "POST") {
      const t = db.transfers.find((x) => x.id === uploadAction[1] && x.user_id === user.id);
      if (!t) throw new ApiError("TRANSFER_NOT_FOUND", "Transfer does not exist.", 404);
      if (uploadAction[2] === "cancel") {
        t.status = "cancelled";
        t.chunks = {};
        saveDb(db);
        return json(transferView(t));
      }
      if (!t.received.every(Boolean)) {
        throw new ApiError("CHUNK_INVALID", `Missing chunks: ${t.received.map((ok, i) => (ok ? -1 : i)).filter((i) => i >= 0).slice(0, 12)}`, 400);
      }
      const partsBuf = [];
      for (let i = 0; i < t.total_chunks; i++) partsBuf.push(Buffer.from(t.chunks[String(i)], "base64"));
      const assembled = Buffer.concat(partsBuf);
      const digest = sha256Hex(assembled);
      if (t.expected_hash && t.expected_hash !== digest) {
        t.status = "failed";
        t.error = "integrity";
        db.metrics.failed += 1;
        db.audit.push(audit("INTEGRITY_FAILURE", "file", user.id, t.logical_path, ipOf(req)));
        saveDb(db);
        throw new ApiError("INTEGRITY_FAILURE", "Assembled file hash does not match.", 400);
      }
      if (assembled.length !== t.bytes_total) {
        t.status = "failed";
        db.metrics.failed += 1;
        saveDb(db);
        throw new ApiError("INTEGRITY_FAILURE", "Assembled size does not match.", 400);
      }
      let blob = db.blobs.find((b) => b.content_hash === digest);
      if (!blob) {
        const cipher = encryptBytes(assembled, Buffer.from(digest));
        blob = {
          id: id(),
          content_hash: digest,
          size: assembled.length,
          encrypted_size: cipher.length,
          ref_count: 1,
          cipher_b64: cipher.toString("base64"),
        };
        db.blobs.push(blob);
      } else {
        blob.ref_count += 1;
      }
      const rec = attachBlob(user, t.logical_path, blob.id, t.bytes_total, digest, t.mime_type, db);
      t.file_id = rec.id;
      t.status = "completed";
      t.chunks = {};
      t.updated_at = iso();
      db.audit.push(audit("FILE_UPLOAD", "ok", user.id, t.logical_path, ipOf(req)));
      db.metrics.uploads += 1;
      db.metrics.bytes_up += t.bytes_total;
      saveDb(db);
      return json(transferView(t));
    }

    if (path === "/transfers" && req.method === "GET") {
      return json(db.transfers.filter((t) => t.user_id === user.id).slice(0, 50).map(transferView));
    }

    if (path === "/downloads/init" && req.method === "POST") {
      const fileId = req.nextUrl.searchParams.get("file_id") || "";
      const version = req.nextUrl.searchParams.get("version");
      const rec = ownedFile(user, fileId, db.files);
      if (rec.is_dir || !rec.blob_id) throw new ApiError("FILE_NOT_FOUND", "File has no downloadable content.", 404);
      let blobId = rec.blob_id;
      let size = rec.size;
      let digest = rec.content_hash;
      if (version != null) {
        const row = db.versions.find((v) => v.file_id === rec.id && v.version === Number(version));
        if (!row) throw new ApiError("NOT_FOUND", "Version does not exist.", 404);
        blobId = row.blob_id;
        size = row.size;
        digest = row.content_hash;
      }
      const blob = db.blobs.find((b) => b.id === blobId);
      if (!blob) throw new ApiError("FILE_NOT_FOUND", "Blob is missing.", 404);
      const plain = decryptBytes(Buffer.from(blob.cipher_b64, "base64"), Buffer.from(digest || ""));
      const actual = sha256Hex(plain);
      if (digest && actual !== digest) {
        db.metrics.failed += 1;
        db.audit.push(audit("INTEGRITY_FAILURE", "download", user.id, rec.logical_path, ipOf(req)));
        saveDb(db);
        throw new ApiError("INTEGRITY_FAILURE", "Stored file failed integrity verification.", 409);
      }
      const chunkSize = 256 * 1024;
      const total = Math.max(1, Math.ceil(size / chunkSize));
      const t: Transfer = {
        id: id(),
        user_id: user.id,
        file_id: rec.id,
        direction: "download",
        status: "in_progress",
        filename: rec.name,
        logical_path: rec.logical_path,
        mime_type: rec.mime_type,
        bytes_total: size,
        bytes_done: 0,
        chunk_size: chunkSize,
        total_chunks: total,
        received: Array(total).fill(false),
        chunks: {},
        expected_hash: digest,
        error: null,
        assembled_b64: plain.toString("base64"),
        created_at: iso(),
        updated_at: iso(),
      };
      db.transfers.unshift(t);
      saveDb(db);
      return json(transferView(t));
    }

    const dlChunk = path.match(/^\/downloads\/([^/]+)\/chunks\/(\d+)$/);
    if (dlChunk && req.method === "GET") {
      const t = db.transfers.find((x) => x.id === dlChunk[1] && x.user_id === user.id);
      if (!t || t.direction !== "download") throw new ApiError("TRANSFER_NOT_FOUND", "Not a download transfer.", 404);
      const index = Number(dlChunk[2]);
      if (index < 0 || index >= t.total_chunks) throw new ApiError("CHUNK_INVALID", "Chunk index is out of range.", 400);
      const plain = Buffer.from(t.assembled_b64 || "", "base64");
      const data = plain.subarray(index * t.chunk_size, (index + 1) * t.chunk_size);
      if (!t.received[index]) {
        t.received[index] = true;
        t.bytes_done += data.length;
      }
      if (t.received.every(Boolean)) {
        t.status = "completed";
        db.metrics.downloads += 1;
        db.metrics.bytes_down += t.bytes_total;
        db.audit.push(audit("FILE_DOWNLOAD", "ok", user.id, t.logical_path, ipOf(req)));
      }
      saveDb(db);
      return new NextResponse(data, {
        headers: {
          "content-type": "application/octet-stream",
          "x-chunk-checksum": sha256Hex(data),
        },
      });
    }

    if (path === "/sync/manifest" && req.method === "GET") {
      return json({
        files: db.files
          .filter((f) => f.owner_id === user.id && !f.is_dir)
          .map((f) => ({
            file_id: f.id,
            path: f.logical_path,
            size: f.size,
            hash: f.content_hash,
            version: f.version,
            modified_at: f.updated_at,
          })),
      });
    }
    if (path === "/sync/compare" && req.method === "POST") {
      const body = await req.json();
      const remote = db.files.filter((f) => f.owner_id === user.id && !f.is_dir);
      const localPaths = new Set<string>();
      const results = [];
      for (const raw of body.entries || []) {
        const p = canonicalizeLogicalPath(String(raw.path || ""));
        localPaths.add(p);
        const rem = remote.find((f) => f.logical_path === p);
        let status = "UNCHANGED";
        if (!rem) status = "LOCAL_ONLY";
        else if (!raw.hash) status = "REMOTE_ONLY";
        else if (raw.hash !== rem.content_hash) status = "CONFLICT";
        if (status === "CONFLICT") db.audit.push(audit("CONFLICT", "detected", user.id, p, ipOf(req)));
        results.push({
          logical_path: p,
          local_hash: raw.hash || null,
          remote_hash: rem?.content_hash || null,
          local_mtime: raw.modified_at || null,
          remote_mtime: rem?.updated_at || null,
          local_size: raw.size ?? null,
          remote_size: rem?.size ?? null,
          local_version: raw.version ?? null,
          remote_version: rem?.version ?? null,
          status,
        });
      }
      for (const rem of remote) {
        if (!localPaths.has(rem.logical_path)) {
          results.push({
            logical_path: rem.logical_path,
            local_hash: null,
            remote_hash: rem.content_hash,
            local_mtime: null,
            remote_mtime: rem.updated_at,
            local_size: null,
            remote_size: rem.size,
            local_version: null,
            remote_version: rem.version,
            status: "REMOTE_ONLY",
          });
        }
      }
      db.audit.push(audit("SYNC", "compared", user.id, null, ipOf(req)));
      saveDb(db);
      return json(results);
    }
    if (path === "/sync/resolve" && req.method === "POST") {
      const body = await req.json();
      const p = canonicalizeLogicalPath(body.logical_path);
      db.audit.push(audit("CONFLICT", body.resolution, user.id, p, ipOf(req), { resolution: body.resolution }));
      saveDb(db);
      return json({ status: "ok", resolution: body.resolution, path: p });
    }
    if (path === "/sync/stats" && req.method === "GET") {
      const files = db.files.filter((f) => f.owner_id === user.id && !f.is_dir);
      const types: Record<string, number> = {};
      for (const f of files) {
        const key = (f.mime_type || "unknown").split("/")[0];
        types[key] = (types[key] || 0) + 1;
      }
      const largest = [...files].sort((a, b) => b.size - a.size).slice(0, 5);
      return json({
        used: user.storage_used,
        quota: db.config.max_storage_per_user,
        free: Math.max(0, db.config.max_storage_per_user - user.storage_used),
        file_count: db.files.filter((f) => f.owner_id === user.id).length,
        largest: largest.map((f) => ({ name: f.name, size: f.size, path: f.logical_path })),
        types,
      });
    }

    if (path.startsWith("/admin")) {
      if (user.role !== "admin") throw new ApiError("FORBIDDEN", "Insufficient permissions.", 403);
      if (path === "/admin/overview" && req.method === "GET") {
        const day = Date.now() - 24 * 3600 * 1000;
        return json({
          total_users: db.users.length,
          active_users: db.users.filter((u) => u.is_active).length,
          active_sessions: db.sessions.filter((s) => !s.revoked && new Date(s.expires_at) > new Date()).length,
          websocket_clients: 0,
          failed_logins_24h: db.audit.filter((a) => a.event === "LOGIN_FAILURE" && new Date(a.created_at).getTime() >= day)
            .length,
          metrics: {
            uploads: db.metrics.uploads,
            downloads: db.metrics.downloads,
            bytes_uploaded: db.metrics.bytes_up,
            bytes_downloaded: db.metrics.bytes_down,
            failed_transfers: db.metrics.failed,
            auth_failures: db.metrics.auth_failures,
            average_transfer_seconds: 0,
          },
          uptime_seconds: 0,
          registration_enabled: db.config.registration_enabled,
        });
      }
      if (path === "/admin/users" && req.method === "GET") return json(db.users.map(publicUser));
      const activeMatch = path.match(/^\/admin\/users\/([^/]+)\/active$/);
      if (activeMatch && req.method === "POST") {
        const target = db.users.find((u) => u.id === activeMatch[1]);
        if (!target) throw new ApiError("NOT_FOUND", "User does not exist.", 404);
        const active = req.nextUrl.searchParams.get("active") !== "false";
        if (target.id === user.id && !active) {
          throw new ApiError("FORBIDDEN", "You cannot disable your own account.", 403);
        }
        target.is_active = active;
        if (!active) db.sessions.filter((s) => s.user_id === target.id).forEach((s) => (s.revoked = true));
        db.audit.push(audit("USER_DISABLED", "ok", user.id, target.id, ipOf(req)));
        saveDb(db);
        return json(publicUser(target));
      }
      if (path === "/admin/audit" && req.method === "GET") {
        return json(
          [...db.audit]
            .reverse()
            .slice(0, 200)
            .map((a) => ({ ...a })),
        );
      }
      if (path === "/admin/sessions" && req.method === "GET") {
        return json(
          db.sessions
            .filter((s) => !s.revoked && new Date(s.expires_at) > new Date())
            .map((s) => ({
              id: s.id,
              created_at: s.created_at,
              last_seen_at: s.last_seen_at,
              expires_at: s.expires_at,
              ip_address: s.ip_address,
              user_agent: s.user_agent,
            })),
        );
      }
      if (path === "/admin/config" && req.method === "GET") return json(db.config);
      if (path === "/admin/config" && req.method === "PUT") {
        const body = await req.json();
        db.config = { ...db.config, ...body };
        db.audit.push(audit("CONFIG_CHANGE", "ok", user.id, null, ipOf(req)));
        saveDb(db);
        return json(db.config);
      }
    }

    throw new ApiError("NOT_FOUND", "Unknown route.", 404);
  } catch (err) {
    if (err instanceof PathError) {
      return fail(new ApiError("PATH_INVALID", err.message, 400), requestId);
    }
    if (err instanceof ApiError) return fail(err, requestId);
    console.error(err);
    return fail(new ApiError("INTERNAL_ERROR", "An unexpected error occurred.", 500), requestId);
  }
}

function relocate(user: User, item: FileRec, newPath: string, newName: string, files: FileRec[]) {
  const oldPath = item.logical_path;
  const destParent = files.find((f) => f.owner_id === user.id && f.logical_path === parentLogicalPath(newPath));
  item.name = newName;
  item.logical_path = newPath;
  item.parent_id = destParent?.id ?? null;
  item.updated_at = iso();
  if (item.is_dir) {
    for (const child of files.filter((f) => f.owner_id === user.id && f.logical_path.startsWith(oldPath + "/"))) {
      child.logical_path = newPath + child.logical_path.slice(oldPath.length);
      child.updated_at = iso();
    }
  }
}

function attachBlob(
  user: User,
  logicalPath: string,
  blobId: string,
  size: number,
  contentHash: string,
  mimeType: string | null,
  db: Awaited<ReturnType<typeof loadDb>>,
): FileRec {
  const p = canonicalizeLogicalPath(logicalPath);
  const [parentPath, name] = splitName(p);
  const parent = ensureDir(user, parentPath, db.files);
  let existing = db.files.find((f) => f.owner_id === user.id && f.logical_path === p);
  const mime = mimeType || detectMime(name);
  if (!existing) {
    existing = {
      id: id(),
      owner_id: user.id,
      parent_id: parent?.id ?? null,
      name,
      logical_path: p,
      is_dir: false,
      size,
      mime_type: mime,
      content_hash: contentHash,
      blob_id: blobId,
      version: 1,
      created_at: iso(),
      updated_at: iso(),
    };
    db.files.push(existing);
    user.storage_used += size;
  } else {
    if (existing.is_dir) throw new ApiError("CONFLICT", "A directory exists at this path.", 409);
    if (existing.blob_id) {
      const old = db.blobs.find((b) => b.id === existing!.blob_id);
      if (old) old.ref_count = Math.max(0, old.ref_count - 1);
    }
    user.storage_used = Math.max(0, user.storage_used - existing.size) + size;
    existing.size = size;
    existing.mime_type = mime;
    existing.content_hash = contentHash;
    existing.blob_id = blobId;
    existing.version += 1;
    existing.updated_at = iso();
  }
  db.versions.push({
    id: id(),
    file_id: existing.id,
    blob_id: blobId,
    version: existing.version,
    size,
    content_hash: contentHash,
    created_by: user.id,
    created_at: iso(),
  });
  return existing;
}
