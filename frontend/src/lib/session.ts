import "server-only";

export const SESSION_COOKIE_NAME = "merchantop_session";
export const SESSION_VERSION = 1;
export const DEFAULT_SESSION_TTL_SECONDS = 8 * 60 * 60; // 8 hours
export const MIN_SESSION_TTL_SECONDS = 60;
export const MAX_SESSION_TTL_SECONDS = 30 * 24 * 60 * 60; // 30 days
const MIN_SECRET_LENGTH = 32;
const CLOCK_SKEW_SECONDS = 30;

export interface SessionPayload {
  v: number;
  iat: number;
  exp: number;
  sid: string;
}

export function getSessionTtlSeconds(): number {
  const raw = process.env.MERCHANTOP_SESSION_TTL_SECONDS?.trim();
  if (!raw) return DEFAULT_SESSION_TTL_SECONDS;
  if (!/^\d+$/.test(raw)) return DEFAULT_SESSION_TTL_SECONDS;
  const parsed = Number(raw);
  if (
    !Number.isSafeInteger(parsed) ||
    parsed < MIN_SESSION_TTL_SECONDS ||
    parsed > MAX_SESSION_TTL_SECONDS
  ) {
    return DEFAULT_SESSION_TTL_SECONDS;
  }
  return parsed;
}

export function isSecureCookieEnabled(): boolean {
  const override = process.env.MERCHANTOP_COOKIE_SECURE?.trim().toLowerCase();
  if (override === "false") return false;
  if (override === "true") return true;
  return process.env.NODE_ENV === "production";
}

export function buildSessionCookieOptions(maxAge: number) {
  return {
    httpOnly: true,
    sameSite: "lax" as const,
    path: "/",
    secure: isSecureCookieEnabled(),
    maxAge,
  };
}

export function buildClearedSessionCookieOptions() {
  return {
    ...buildSessionCookieOptions(0),
    expires: new Date(0),
  };
}

function getPrimarySessionSecret(): string | null {
  const primary = process.env.MERCHANTOP_SESSION_SECRET?.trim() ?? "";
  if (primary.length < MIN_SECRET_LENGTH) {
    return null;
  }
  return primary;
}

function getVerificationSecrets(): string[] {
  const primary = getPrimarySessionSecret();
  if (!primary) return [];
  const secrets = [primary];
  const secondary = process.env.MERCHANTOP_SESSION_SECRET_SECONDARY?.trim() ?? "";
  if (secondary.length >= MIN_SECRET_LENGTH) {
    secrets.push(secondary);
  }
  return secrets;
}

function encodeBase64Url(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function decodeBase64Url(input: string): Uint8Array | null {
  if (!/^[A-Za-z0-9_-]+$/.test(input)) {
    return null;
  }
  const padded = input + "=".repeat((4 - (input.length % 4)) % 4);
  const base64 = padded.replace(/-/g, "+").replace(/_/g, "/");
  try {
    const binary = atob(base64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
  } catch {
    return null;
  }
}

function constantTimeEqual(a: Uint8Array, b: Uint8Array): boolean {
  if (a.length !== b.length || a.length === 0) {
    return false;
  }
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) {
    diff |= a[i] ^ b[i];
  }
  return diff === 0;
}

async function importHmacKey(secret: string): Promise<CryptoKey> {
  const enc = new TextEncoder();
  return globalThis.crypto.subtle.importKey(
    "raw",
    enc.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
}

async function signData(secret: string, data: string): Promise<Uint8Array> {
  const key = await importHmacKey(secret);
  const enc = new TextEncoder();
  const sig = await globalThis.crypto.subtle.sign("HMAC", key, enc.encode(data));
  return new Uint8Array(sig);
}

function generateSessionId(): string {
  const bytes = new Uint8Array(16);
  globalThis.crypto.getRandomValues(bytes);
  return encodeBase64Url(bytes);
}

export async function createSessionToken(
  nowSeconds: number = Math.floor(Date.now() / 1000),
  ttlSeconds: number = getSessionTtlSeconds()
): Promise<string | null> {
  const primarySecret = getPrimarySessionSecret();
  if (!primarySecret) {
    return null;
  }
  const safeTtl =
    Number.isSafeInteger(ttlSeconds) &&
    ttlSeconds >= MIN_SESSION_TTL_SECONDS &&
    ttlSeconds <= MAX_SESSION_TTL_SECONDS
      ? ttlSeconds
      : DEFAULT_SESSION_TTL_SECONDS;
  const payload: SessionPayload = {
    v: SESSION_VERSION,
    iat: nowSeconds,
    exp: nowSeconds + safeTtl,
    sid: generateSessionId(),
  };
  const payloadBytes = new TextEncoder().encode(JSON.stringify(payload));
  const payloadPart = encodeBase64Url(payloadBytes);
  const signingInput = `v${SESSION_VERSION}.${payloadPart}`;
  const sigBytes = await signData(primarySecret, signingInput);
  return `${signingInput}.${encodeBase64Url(sigBytes)}`;
}

export async function verifySessionToken(
  token: string | undefined | null,
  nowSeconds: number = Math.floor(Date.now() / 1000)
): Promise<SessionPayload | null> {
  if (!token || typeof token !== "string") {
    return null;
  }
  const secrets = getVerificationSecrets();
  if (secrets.length === 0) {
    return null;
  }

  const parts = token.split(".");
  if (parts.length !== 3) {
    return null;
  }
  const [versionPart, payloadPart, sigPart] = parts;
  if (versionPart !== `v${SESSION_VERSION}` || !payloadPart || !sigPart) {
    return null;
  }

  const providedSig = decodeBase64Url(sigPart);
  if (!providedSig) {
    return null;
  }

  const signingInput = `${versionPart}.${payloadPart}`;
  let validSig = false;
  for (const secret of secrets) {
    const expectedSig = await signData(secret, signingInput);
    if (constantTimeEqual(providedSig, expectedSig)) {
      validSig = true;
      break;
    }
  }
  if (!validSig) {
    return null;
  }

  const payloadBytes = decodeBase64Url(payloadPart);
  if (!payloadBytes) {
    return null;
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(new TextDecoder().decode(payloadBytes));
  } catch {
    return null;
  }

  if (!parsed || typeof parsed !== "object") {
    return null;
  }
  const record = parsed as Record<string, unknown>;
  const { v, iat, exp, sid } = record;
  if (
    v !== SESSION_VERSION ||
    typeof iat !== "number" ||
    !Number.isFinite(iat) ||
    typeof exp !== "number" ||
    !Number.isFinite(exp) ||
    typeof sid !== "string" ||
    sid.length < 16
  ) {
    return null;
  }

  if (iat > nowSeconds + CLOCK_SKEW_SECONDS) {
    return null;
  }
  if (exp <= nowSeconds) {
    return null;
  }
  if (exp <= iat) {
    return null;
  }

  return { v, iat, exp, sid };
}
