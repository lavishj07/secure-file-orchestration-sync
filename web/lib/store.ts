import { mkdirSync, readFileSync, writeFileSync, existsSync } from "fs";
import { join } from "path";
import { tmpdir } from "os";
import { hashPassword, sha256Hex } from "./crypto";

export type Role = "admin" | "user";

export type User = {
  id: string;
  username: string;
  email: string;
  password_hash: string;
  role: Role;
  is_active: boolean;
  failed_logins: number;
  locked_until: string | null;
  last_login_at: string | null;
  storage_used: number;
  created_at: string;
  updated_at: string;
};

export type Session = {
  id: string;
  user_id: string;
  token_hash: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  ip_address: string | null;
  user_agent: string | null;
  revoked: boolean;
};

export type BlobRec = {
  id: string;
  content_hash: string;
  size: number;
  encrypted_size: number;
  ref_count: number;
  cipher_b64: string;
};

export type FileRec = {
  id: string;
  owner_id: string;
  parent_id: string | null;
  name: string;
  logical_path: string;
  is_dir: boolean;
  size: number;
  mime_type: string | null;
  content_hash: string | null;
  blob_id: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type FileVersion = {
  id: string;
  file_id: string;
  blob_id: string;
  version: number;
  size: number;
  content_hash: string;
  created_by: string;
  created_at: string;
};

export type Transfer = {
  id: string;
  user_id: string;
  file_id: string | null;
  direction: string;
  status: string;
  filename: string;
  logical_path: string;
  mime_type: string | null;
  bytes_total: number;
  bytes_done: number;
  chunk_size: number;
  total_chunks: number;
  received: boolean[];
  chunks: Record<string, string>;
  expected_hash: string | null;
  error: string | null;
  assembled_b64?: string;
  created_at: string;
  updated_at: string;
};

export type Audit = {
  id: string;
  created_at: string;
  user_id: string | null;
  event: string;
  result: string;
  resource: string | null;
  ip_address: string | null;
  metadata: Record<string, unknown>;
};

export type Config = {
  max_file_size: number;
  max_storage_per_user: number;
  max_concurrent_transfers: number;
  session_timeout_minutes: number;
  login_attempt_threshold: number;
  rate_limit_login: number;
  rate_limit_api: number;
  registration_enabled: boolean;
};

export type Db = {
  users: User[];
  sessions: Session[];
  blobs: BlobRec[];
  files: FileRec[];
  versions: FileVersion[];
  transfers: Transfer[];
  audit: Audit[];
  config: Config;
  metrics: {
    uploads: number;
    downloads: number;
    bytes_up: number;
    bytes_down: number;
    failed: number;
    auth_failures: number;
  };
};

const g = globalThis as unknown as { __sfosDb?: Db; __sfosSaveTimer?: NodeJS.Timeout };

function storePath(): string {
  if (process.env.VERCEL) return join(tmpdir(), "sfos-store.json");
  const here = process.cwd();
  const dir = here.endsWith("web") ? join(here, "..", "data") : join(here, "data");
  try {
    mkdirSync(dir, { recursive: true });
  } catch {
    /* ignore */
  }
  return join(dir, "web-store.json");
}

function nowIso(): string {
  return new Date().toISOString();
}

function uid(): string {
  return crypto.randomUUID();
}

async function seed(): Promise<Db> {
  const created = nowIso();
  const adminHash = await hashPassword("AdminDemo!234");
  const userHash = await hashPassword("UserDemo!2345");
  const admin: User = {
    id: uid(),
    username: "admin",
    email: "admin@localhost",
    password_hash: adminHash,
    role: "admin",
    is_active: true,
    failed_logins: 0,
    locked_until: null,
    last_login_at: null,
    storage_used: 0,
    created_at: created,
    updated_at: created,
  };
  const demo: User = {
    id: uid(),
    username: "demo",
    email: "demo@localhost",
    password_hash: userHash,
    role: "user",
    is_active: true,
    failed_logins: 0,
    locked_until: null,
    last_login_at: null,
    storage_used: 0,
    created_at: created,
    updated_at: created,
  };
  const folder: FileRec = {
    id: uid(),
    owner_id: demo.id,
    parent_id: null,
    name: "Welcome",
    logical_path: "/Welcome",
    is_dir: true,
    size: 0,
    mime_type: null,
    content_hash: null,
    blob_id: null,
    version: 0,
    created_at: created,
    updated_at: created,
  };
  return {
    users: [admin, demo],
    sessions: [],
    blobs: [],
    files: [folder],
    versions: [],
    transfers: [],
    audit: [
      {
        id: uid(),
        created_at: created,
        user_id: admin.id,
        event: "LOGIN_SUCCESS",
        result: "seed",
        resource: null,
        ip_address: "127.0.0.1",
        metadata: { note: "development seed" },
      },
    ],
    config: {
      max_file_size: 50 * 1024 * 1024,
      max_storage_per_user: 200 * 1024 * 1024,
      max_concurrent_transfers: 4,
      session_timeout_minutes: 60,
      login_attempt_threshold: 5,
      rate_limit_login: 20,
      rate_limit_api: 240,
      registration_enabled: true,
    },
    metrics: { uploads: 0, downloads: 0, bytes_up: 0, bytes_down: 0, failed: 0, auth_failures: 0 },
  };
}

function persist(db: Db) {
  try {
    writeFileSync(storePath(), JSON.stringify(db));
  } catch {
    /* serverless may be read-only besides /tmp */
  }
}

export async function loadDb(): Promise<Db> {
  if (g.__sfosDb) return g.__sfosDb;
  const path = storePath();
  if (existsSync(path)) {
    try {
      g.__sfosDb = JSON.parse(readFileSync(path, "utf8")) as Db;
      return g.__sfosDb;
    } catch {
      /* fall through */
    }
  }
  g.__sfosDb = await seed();
  persist(g.__sfosDb);
  return g.__sfosDb;
}

export function saveDb(db: Db) {
  g.__sfosDb = db;
  persist(db);
}

export function id(): string {
  return uid();
}

export function iso(): string {
  return nowIso();
}

export function hashToken(token: string): string {
  return sha256Hex(token);
}

export function publicUser(user: User) {
  return {
    id: user.id,
    username: user.username,
    email: user.email,
    role: user.role,
    is_active: user.is_active,
    created_at: user.created_at,
    last_login_at: user.last_login_at,
    storage_used: user.storage_used,
  };
}
