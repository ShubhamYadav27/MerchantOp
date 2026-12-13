import "server-only";
import { scryptSync, timingSafeEqual } from "node:crypto";

const VERSION_PREFIX = "v1";
const ALGORITHM = "scrypt";
const MIN_N = 16384;
const MAX_N = 1048576;
const MIN_R = 8;
const MAX_R = 32;
const MIN_P = 1;
const MAX_P = 16;
const EXPECTED_KEY_BYTES = 64;
const MIN_SALT_BYTES = 16;
const MAX_SCRYPT_MEM_BYTES = 128 * 1024 * 1024;

interface ParsedScryptHash {
  N: number;
  r: number;
  p: number;
  salt: Buffer;
  hash: Buffer;
}

function isPowerOfTwo(value: number): boolean {
  return value > 0 && (value & (value - 1)) === 0;
}

export function parseScryptHash(storedHash: string | undefined | null): ParsedScryptHash | null {
  if (!storedHash || typeof storedHash !== "string") {
    return null;
  }
  const trimmed = storedHash.trim();
  const parts = trimmed.split("$");
  if (parts.length !== 7) {
    return null;
  }

  const [version, algo, nStr, rStr, pStr, saltHex, hashHex] = parts;
  if (version !== VERSION_PREFIX || algo !== ALGORITHM) {
    return null;
  }

  if (!/^\d+$/.test(nStr) || !/^\d+$/.test(rStr) || !/^\d+$/.test(pStr)) {
    return null;
  }

  const N = Number(nStr);
  const r = Number(rStr);
  const p = Number(pStr);

  if (
    !Number.isSafeInteger(N) ||
    !isPowerOfTwo(N) ||
    N < MIN_N ||
    N > MAX_N ||
    !Number.isSafeInteger(r) ||
    r < MIN_R ||
    r > MAX_R ||
    !Number.isSafeInteger(p) ||
    p < MIN_P ||
    p > MAX_P
  ) {
    return null;
  }

  if (128 * N * r > MAX_SCRYPT_MEM_BYTES) {
    return null;
  }

  if (!/^[0-9a-f]+$/i.test(saltHex) || saltHex.length % 2 !== 0) {
    return null;
  }
  if (!/^[0-9a-f]+$/i.test(hashHex) || hashHex.length !== EXPECTED_KEY_BYTES * 2) {
    return null;
  }

  const salt = Buffer.from(saltHex, "hex");
  const hash = Buffer.from(hashHex, "hex");
  if (salt.length < MIN_SALT_BYTES || hash.length !== EXPECTED_KEY_BYTES) {
    return null;
  }

  return { N, r, p, salt, hash };
}

export function verifyPassword(password: string, storedHash: string | undefined | null): boolean {
  if (typeof password !== "string" || password.length === 0 || password.length > 1024) {
    return false;
  }
  const parsed = parseScryptHash(storedHash);
  if (!parsed) {
    return false;
  }

  try {
    const derived = scryptSync(password, parsed.salt, parsed.hash.length, {
      N: parsed.N,
      r: parsed.r,
      p: parsed.p,
      maxmem: MAX_SCRYPT_MEM_BYTES,
    });
    if (derived.length !== parsed.hash.length) {
      return false;
    }
    return timingSafeEqual(derived, parsed.hash);
  } catch {
    return false;
  }
}

export function verifyAdminPasswordFromEnv(password: string): { configured: boolean; valid: boolean } {
  const storedHash = process.env.MERCHANTOP_ADMIN_PASSWORD_HASH?.trim() ?? "";
  const parsed = parseScryptHash(storedHash);
  if (!parsed) {
    return { configured: false, valid: false };
  }
  return { configured: true, valid: verifyPassword(password, storedHash) };
}
