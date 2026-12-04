export class ApiError extends Error {
  constructor(
    public status: number,
    public error_code: string,
    message: string,
  ) {
    super(message);
  }
}

const TOKEN_KEY = "sfos_token";
const SESSION_KEY = "sfos_session";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setSession(token: string, session: unknown) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(SESSION_KEY, JSON.stringify(session));
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(SESSION_KEY);
}

export function getSession(): Record<string, unknown> | null {
  const raw = localStorage.getItem(SESSION_KEY);
  return raw ? JSON.parse(raw) : null;
}

async function request(method: string, path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (!headers.has("Content-Type") && init.body && !(init.body instanceof ArrayBuffer) && !(init.body instanceof Uint8Array)) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(path, { ...init, method, headers });
  const type = res.headers.get("content-type") || "";
  if (res.status >= 400) {
    const body = type.includes("json") ? await res.json() : { error_code: "INTERNAL_ERROR", message: await res.text() };
    throw new ApiError(res.status, body.error_code || "INTERNAL_ERROR", body.message || "Request failed");
  }
  if (type.includes("json")) return res.json();
  return res.arrayBuffer();
}

export const api = {
  login: (username: string, password: string, remember: boolean) =>
    request("POST", "/api/v1/auth/login", { body: JSON.stringify({ username, password, remember }) }),
  register: (username: string, email: string, password: string) =>
    request("POST", "/api/v1/auth/register", {
      body: JSON.stringify({ username, email, password, accept_terms: true }),
    }),
  me: () => request("GET", "/api/v1/auth/me"),
  logout: () => request("POST", "/api/v1/auth/logout"),
  list: (path = "/") => request("GET", `/api/v1/files?path=${encodeURIComponent(path)}`),
  mkdir: (path: string) => request("POST", "/api/v1/files/mkdir", { body: JSON.stringify({ path }) }),
  rename: (id: string, name: string) => request("PATCH", `/api/v1/files/${id}`, { body: JSON.stringify({ name }) }),
  move: (id: string, destination_dir: string) =>
    request("POST", `/api/v1/files/${id}/move`, { body: JSON.stringify({ destination_dir }) }),
  copy: (id: string, destination_dir: string) =>
    request("POST", `/api/v1/files/${id}/copy`, { body: JSON.stringify({ destination_dir }) }),
  delete: (id: string) => request("DELETE", `/api/v1/files/${id}`),
  search: (q: string) => request("GET", `/api/v1/files/search?q=${encodeURIComponent(q)}`),
  versions: (id: string) => request("GET", `/api/v1/files/${id}/versions`),
  restore: (id: string, version: number) => request("POST", `/api/v1/files/${id}/restore?version=${version}`),
  stats: () => request("GET", "/api/v1/sync/stats"),
  transfers: () => request("GET", "/api/v1/transfers"),
  sessions: () => request("GET", "/api/v1/auth/sessions"),
  revokeOthers: () => request("POST", "/api/v1/auth/sessions/revoke-others"),
  changePassword: (current_password: string, new_password: string) =>
    request("POST", "/api/v1/auth/password", { body: JSON.stringify({ current_password, new_password }) }),
  compare: (entries: unknown[]) => request("POST", "/api/v1/sync/compare", { body: JSON.stringify({ entries }) }),
  resolve: (logical_path: string, resolution: string) =>
    request("POST", "/api/v1/sync/resolve", { body: JSON.stringify({ logical_path, resolution }) }),
  adminOverview: () => request("GET", "/api/v1/admin/overview"),
  adminUsers: () => request("GET", "/api/v1/admin/users"),
  adminAudit: () => request("GET", "/api/v1/admin/audit"),
  adminConfig: () => request("GET", "/api/v1/admin/config"),
  adminSaveConfig: (body: unknown) => request("PUT", "/api/v1/admin/config", { body: JSON.stringify(body) }),
  setActive: (id: string, active: boolean) =>
    request("POST", `/api/v1/admin/users/${id}/active?active=${active}`),
  health: () => request("GET", "/api/health"),
};

export async function sha256Hex(buf: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", buf);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export async function uploadFile(file: File, remotePath: string, onProgress?: (pct: number) => void) {
  const buf = await file.arrayBuffer();
  const hash = await sha256Hex(buf);
  const chunkSize = 256 * 1024;
  const init = await request("POST", "/api/v1/uploads/init", {
    body: JSON.stringify({
      path: remotePath,
      size: file.size,
      chunk_size: chunkSize,
      content_hash: hash,
      mime_type: file.type || null,
    }),
  });
  if (init.deduplicated) {
    onProgress?.(100);
    return init;
  }
  const total = init.total_chunks || Math.max(1, Math.ceil(file.size / chunkSize));
  const received = new Set<number>(init.received_chunks || []);
  const bytes = new Uint8Array(buf);
  for (let i = 0; i < total; i++) {
    if (received.has(i)) continue;
    const chunk = bytes.slice(i * chunkSize, (i + 1) * chunkSize);
    const checksum = await sha256Hex(chunk.buffer.slice(chunk.byteOffset, chunk.byteOffset + chunk.byteLength));
    const headers: Record<string, string> = { "X-Chunk-Checksum": checksum };
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    const res = await fetch(`/api/v1/uploads/${init.transfer_id}/chunks/${i}`, {
      method: "PUT",
      headers,
      body: chunk,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ message: "Chunk failed" }));
      throw new ApiError(res.status, err.error_code || "CHUNK_INVALID", err.message);
    }
    onProgress?.(Math.round(((i + 1) / total) * 100));
  }
  return request("POST", `/api/v1/uploads/${init.transfer_id}/complete`);
}

export async function downloadFile(fileId: string, name: string, version?: number) {
  const qs = version != null ? `?file_id=${fileId}&version=${version}` : `?file_id=${fileId}`;
  const init = await request("POST", `/api/v1/downloads/init${qs}`);
  const parts: Uint8Array[] = [];
  for (let i = 0; i < init.total_chunks; i++) {
    const buf = (await request("GET", `/api/v1/downloads/${init.id}/chunks/${i}`)) as ArrayBuffer;
    parts.push(new Uint8Array(buf));
  }
  const blob = new Blob(parts);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

export async function previewFile(fileId: string): Promise<{ blob: Blob; type: string }> {
  const token = getToken();
  const res = await fetch(`/api/v1/files/${fileId}/preview`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new ApiError(res.status, "PREVIEW", "Preview failed");
  const type = res.headers.get("content-type") || "application/octet-stream";
  return { blob: await res.blob(), type };
}
