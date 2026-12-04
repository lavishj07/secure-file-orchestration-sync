const UNSAFE = /[\x00-\x1f\\]|[\x7f]/;
const RESERVED = new Set([".", ".."]);

export class PathError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "PathError";
  }
}

export function sanitizeFilename(name: string, maxLength = 255): string {
  const trimmed = (name || "").trim();
  if (!trimmed) throw new PathError("Filename is empty.");
  if (RESERVED.has(trimmed)) throw new PathError("Filename is reserved.");
  if (UNSAFE.test(trimmed) || trimmed.includes("/") || trimmed.includes("\\")) {
    throw new PathError("Filename contains illegal characters.");
  }
  if (trimmed.length > maxLength) throw new PathError("Filename exceeds maximum length.");
  return trimmed;
}

export function canonicalizeLogicalPath(path: string, maxDepth = 16): string {
  if (path == null) throw new PathError("Path is required.");
  let raw = String(path).replace(/\\/g, "/");
  if (raw.startsWith("//") || /^[a-zA-Z]:/.test(raw)) {
    throw new PathError("Absolute host paths are not allowed.");
  }
  if (raw.includes("\0")) throw new PathError("Path contains a null byte.");
  if (!raw.startsWith("/")) raw = `/${raw}`;
  const parts: string[] = [];
  for (const part of raw.split("/")) {
    if (!part) continue;
    if (RESERVED.has(part) || part.startsWith("~")) {
      throw new PathError("Path traversal is not allowed.");
    }
    parts.push(sanitizeFilename(part));
  }
  if (parts.length > maxDepth) throw new PathError("Path exceeds maximum directory depth.");
  return parts.length ? `/${parts.join("/")}` : "/";
}

export function parentLogicalPath(path: string): string {
  const canon = canonicalizeLogicalPath(path);
  if (canon === "/") return "/";
  const idx = canon.lastIndexOf("/");
  return idx <= 0 ? "/" : canon.slice(0, idx);
}

export function splitName(path: string): [string, string] {
  const canon = canonicalizeLogicalPath(path);
  if (canon === "/") return ["/", ""];
  const parent = parentLogicalPath(canon);
  const name = canon.slice(canon.lastIndexOf("/") + 1);
  return [parent, name];
}

export function joinLogical(parent: string, name: string): string {
  const p = canonicalizeLogicalPath(parent);
  const n = sanitizeFilename(name);
  return p === "/" ? `/${n}` : `${p}/${n}`;
}
