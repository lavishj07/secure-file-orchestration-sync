import { createCipheriv, createDecipheriv, createHash, randomBytes, timingSafeEqual } from "crypto";
import bcrypt from "bcryptjs";

const FRAME = 1024 * 1024;

export function sha256Hex(data: Buffer | string): string {
  return createHash("sha256").update(data).digest("hex");
}

export async function hashPassword(password: string): Promise<string> {
  return bcrypt.hash(password, 12);
}

export async function verifyPassword(password: string, hash: string): Promise<boolean> {
  return bcrypt.compare(password, hash);
}

export function newToken(): string {
  return randomBytes(32).toString("base64url");
}

export function loadAesKey(): Buffer {
  const raw = process.env.ENCRYPTION_KEY || process.env.SFOS_ENCRYPTION_KEY || "";
  if (raw) {
    const buf = Buffer.from(raw, "base64");
    if (buf.length === 32) return buf;
  }
  // Deterministic demo key only when env is missing (Vercel preview / local web).
  return createHash("sha256").update("sfos-web-dev-key-not-for-production").digest();
}

export function encryptBytes(plain: Buffer, aad: Buffer): Buffer {
  const key = loadAesKey();
  const frames: Buffer[] = [];
  let index = 0;
  for (let offset = 0; offset < plain.length || (plain.length === 0 && index === 0); offset += FRAME) {
    const slice = plain.subarray(offset, offset + FRAME);
    const nonce = randomBytes(12);
    const cipher = createCipheriv("aes-256-gcm", key, nonce);
    cipher.setAAD(Buffer.concat([aad, Buffer.from([index >> 24, index >> 16, index >> 8, index])]));
    const enc = Buffer.concat([cipher.update(slice), cipher.final()]);
    const tag = cipher.getAuthTag();
    const payload = Buffer.concat([nonce, enc, tag]);
    const header = Buffer.alloc(4);
    header.writeUInt32BE(payload.length);
    frames.push(header, payload);
    index += 1;
    if (plain.length === 0) break;
  }
  return Buffer.concat(frames);
}

export function decryptBytes(blob: Buffer, aad: Buffer): Buffer {
  const key = loadAesKey();
  const out: Buffer[] = [];
  let offset = 0;
  let index = 0;
  while (offset < blob.length) {
    const length = blob.readUInt32BE(offset);
    offset += 4;
    const payload = blob.subarray(offset, offset + length);
    offset += length;
    const nonce = payload.subarray(0, 12);
    const tag = payload.subarray(payload.length - 16);
    const enc = payload.subarray(12, payload.length - 16);
    const decipher = createDecipheriv("aes-256-gcm", key, nonce);
    decipher.setAAD(Buffer.concat([aad, Buffer.from([index >> 24, index >> 16, index >> 8, index])]));
    decipher.setAuthTag(tag);
    out.push(Buffer.concat([decipher.update(enc), decipher.final()]));
    index += 1;
  }
  return Buffer.concat(out);
}

export function digestEquals(a: string, b: string): boolean {
  const left = Buffer.from(a);
  const right = Buffer.from(b);
  if (left.length !== right.length) return false;
  return timingSafeEqual(left, right);
}

export function passwordStrength(password: string): number {
  let score = 0;
  if (password.length >= 10) score += 1;
  if (password.length >= 14) score += 1;
  if (/[a-z]/.test(password) && /[A-Z]/.test(password)) score += 1;
  if (/\d/.test(password)) score += 1;
  if (/[^A-Za-z0-9]/.test(password)) score += 1;
  return score;
}

export function detectMime(name: string, sample?: Buffer): string {
  if (sample) {
    if (sample.subarray(0, 4).toString() === "%PDF") return "application/pdf";
    if (sample[0] === 0x89 && sample.subarray(1, 4).toString() === "PNG") return "image/png";
    if (sample[0] === 0xff && sample[1] === 0xd8) return "image/jpeg";
  }
  const lower = name.toLowerCase();
  if (lower.endsWith(".txt") || lower.endsWith(".md")) return "text/plain";
  if (lower.endsWith(".json")) return "application/json";
  if (lower.endsWith(".csv")) return "text/csv";
  if (lower.endsWith(".png")) return "image/png";
  if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) return "image/jpeg";
  if (lower.endsWith(".gif")) return "image/gif";
  if (lower.endsWith(".webp")) return "image/webp";
  if (lower.endsWith(".pdf")) return "application/pdf";
  return "application/octet-stream";
}
