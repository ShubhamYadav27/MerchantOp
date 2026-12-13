import "server-only";
import { isIP } from "node:net";

export interface ParsedCidr {
  family: 4 | 6;
  bytes: Uint8Array;
  prefixLen: number;
}

export interface TrustedProxyConfig {
  valid: boolean;
  reason?: string;
  trustProxyHeaders: boolean;
  publicOrigin: string | null;
  trustedProxies: ParsedCidr[];
}

export function parseCanonicalOrigin(raw: string | undefined | null): string | null {
  const trimmed = raw?.trim() ?? "";
  if (!trimmed) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    if (
      (parsed.protocol !== "http:" && parsed.protocol !== "https:") ||
      parsed.username !== "" ||
      parsed.password !== "" ||
      parsed.origin === "null" ||
      parsed.search !== "" ||
      parsed.hash !== "" ||
      (parsed.pathname !== "/" && parsed.pathname !== "")
    ) {
      return null;
    }
    const normalizedInput = trimmed.replace(/\/+$/, "").toLowerCase();
    if (parsed.origin.toLowerCase() !== normalizedInput) {
      return null;
    }
    return parsed.origin.toLowerCase();
  } catch {
    return null;
  }
}

function parseIpv4Bytes(ip: string): Uint8Array | null {
  const parts = ip.split(".");
  if (parts.length !== 4) {
    return null;
  }
  const bytes = new Uint8Array(4);
  for (let i = 0; i < 4; i += 1) {
    const part = parts[i];
    if (!/^\d{1,3}$/.test(part) || (part.length > 1 && part.startsWith("0"))) {
      return null;
    }
    const n = Number(part);
    if (n < 0 || n > 255) {
      return null;
    }
    bytes[i] = n;
  }
  return bytes;
}

function parseIpv6Bytes(ip: string): Uint8Array | null {
  const zoneIdx = ip.indexOf("%");
  const clean = zoneIdx >= 0 ? ip.slice(0, zoneIdx) : ip;
  if (!clean || isIP(clean) !== 6) {
    return null;
  }

  let working = clean.toLowerCase();
  const lastColon = working.lastIndexOf(":");
  if (working.includes(".") && lastColon >= 0) {
    const v4 = parseIpv4Bytes(working.slice(lastColon + 1));
    if (!v4) {
      return null;
    }
    const hi = ((v4[0] << 8) | v4[1]).toString(16);
    const lo = ((v4[2] << 8) | v4[3]).toString(16);
    working = `${working.slice(0, lastColon)}:${hi}:${lo}`;
  }

  const doubleColonParts = working.split("::");
  if (doubleColonParts.length > 2) {
    return null;
  }

  const head = doubleColonParts[0] ? doubleColonParts[0].split(":") : [];
  const tail =
    doubleColonParts.length === 2 && doubleColonParts[1]
      ? doubleColonParts[1].split(":")
      : [];

  if (doubleColonParts.length === 1 && head.length !== 8) {
    return null;
  }
  if (doubleColonParts.length === 2 && head.length + tail.length >= 8) {
    return null;
  }

  const zeroFill =
    doubleColonParts.length === 2 ? 8 - (head.length + tail.length) : 0;
  const groups = [...head, ...Array<string>(zeroFill).fill("0"), ...tail];
  if (groups.length !== 8) {
    return null;
  }

  const bytes = new Uint8Array(16);
  for (let i = 0; i < 8; i += 1) {
    const group = groups[i];
    if (!/^[0-9a-f]{1,4}$/.test(group)) {
      return null;
    }
    const val = parseInt(group, 16);
    bytes[i * 2] = (val >> 8) & 0xff;
    bytes[i * 2 + 1] = val & 0xff;
  }
  return bytes;
}

function isIpv4MappedIpv6(bytes: Uint8Array): boolean {
  for (let i = 0; i < 10; i += 1) {
    if (bytes[i] !== 0) return false;
  }
  return bytes[10] === 0xff && bytes[11] === 0xff;
}

export function normalizeIpAddress(
  rawIp: string | undefined | null
): { family: 4 | 6; bytes: Uint8Array; canonical: string } | null {
  const trimmed = rawIp?.trim() ?? "";
  if (!trimmed) {
    return null;
  }
  const version = isIP(trimmed);
  if (version === 4) {
    const bytes = parseIpv4Bytes(trimmed);
    if (!bytes) {
      return null;
    }
    return { family: 4, bytes, canonical: trimmed };
  }
  if (version === 6) {
    const bytes = parseIpv6Bytes(trimmed);
    if (!bytes) {
      return null;
    }
    if (isIpv4MappedIpv6(bytes)) {
      const v4 = bytes.slice(12, 16);
      const canonical = `${v4[0]}.${v4[1]}.${v4[2]}.${v4[3]}`;
      return { family: 4, bytes: v4, canonical };
    }
    return { family: 6, bytes, canonical: trimmed.toLowerCase() };
  }
  return null;
}

function maskBytesInPlace(bytes: Uint8Array, prefixLen: number): Uint8Array {
  const masked = new Uint8Array(bytes.length);
  const fullBytes = Math.floor(prefixLen / 8);
  const remBits = prefixLen % 8;
  for (let i = 0; i < fullBytes; i += 1) {
    masked[i] = bytes[i];
  }
  if (remBits > 0 && fullBytes < bytes.length) {
    const mask = (0xff << (8 - remBits)) & 0xff;
    masked[fullBytes] = bytes[fullBytes] & mask;
  }
  return masked;
}

function matchesCidrPrefix(
  ipBytes: Uint8Array,
  cidrBytes: Uint8Array,
  prefixLen: number
): boolean {
  const fullBytes = Math.floor(prefixLen / 8);
  const remBits = prefixLen % 8;
  for (let i = 0; i < fullBytes; i += 1) {
    if (ipBytes[i] !== cidrBytes[i]) {
      return false;
    }
  }
  if (remBits > 0) {
    const mask = (0xff << (8 - remBits)) & 0xff;
    if ((ipBytes[fullBytes] & mask) !== (cidrBytes[fullBytes] & mask)) {
      return false;
    }
  }
  return true;
}

export function parseTrustedProxies(raw: string | undefined | null): {
  valid: boolean;
  cidrs: ParsedCidr[];
} {
  const trimmed = raw?.trim() ?? "";
  if (!trimmed) {
    return { valid: true, cidrs: [] };
  }

  const cidrs: ParsedCidr[] = [];
  for (const part of trimmed.split(",")) {
    const entry = part.trim();
    if (!entry) {
      return { valid: false, cidrs: [] };
    }

    const slashParts = entry.split("/");
    if (slashParts.length > 2) {
      return { valid: false, cidrs: [] };
    }

    const parsedIp = normalizeIpAddress(slashParts[0]);
    if (!parsedIp) {
      return { valid: false, cidrs: [] };
    }

    const maxPrefix = parsedIp.family === 4 ? 32 : 128;
    let prefixLen = maxPrefix;
    if (slashParts.length === 2) {
      const prefixStr = slashParts[1].trim();
      if (!/^\d{1,3}$/.test(prefixStr)) {
        return { valid: false, cidrs: [] };
      }
      prefixLen = Number(prefixStr);
      if (!Number.isInteger(prefixLen) || prefixLen < 0 || prefixLen > maxPrefix) {
        return { valid: false, cidrs: [] };
      }
    }

    cidrs.push({
      family: parsedIp.family,
      bytes: maskBytesInPlace(parsedIp.bytes, prefixLen),
      prefixLen,
    });
  }

  return { valid: true, cidrs };
}

export function isIpInTrustedProxies(
  rawIp: string | undefined | null,
  cidrs: readonly ParsedCidr[]
): boolean {
  const parsed = normalizeIpAddress(rawIp);
  if (!parsed || cidrs.length === 0) {
    return false;
  }
  return cidrs.some(
    (cidr) =>
      cidr.family === parsed.family &&
      matchesCidrPrefix(parsed.bytes, cidr.bytes, cidr.prefixLen)
  );
}

export function loadTrustedProxyConfig(): TrustedProxyConfig {
  const rawTrustFlag =
    process.env.MERCHANTOP_TRUST_PROXY_HEADERS?.trim().toLowerCase() ?? "";
  if (rawTrustFlag !== "" && rawTrustFlag !== "true" && rawTrustFlag !== "false") {
    return {
      valid: false,
      reason: "Invalid MERCHANTOP_TRUST_PROXY_HEADERS configuration",
      trustProxyHeaders: false,
      publicOrigin: null,
      trustedProxies: [],
    };
  }
  const trustProxyHeaders = rawTrustFlag === "true";

  const rawPublicOrigin = process.env.MERCHANTOP_PUBLIC_ORIGIN?.trim() ?? "";
  const parsedPublicOrigin = rawPublicOrigin
    ? parseCanonicalOrigin(rawPublicOrigin)
    : null;
  if (rawPublicOrigin && !parsedPublicOrigin) {
    return {
      valid: false,
      reason: "Invalid MERCHANTOP_PUBLIC_ORIGIN configuration",
      trustProxyHeaders,
      publicOrigin: null,
      trustedProxies: [],
    };
  }

  const parsedProxies = parseTrustedProxies(process.env.MERCHANTOP_TRUSTED_PROXIES);
  if (!parsedProxies.valid) {
    return {
      valid: false,
      reason: "Invalid MERCHANTOP_TRUSTED_PROXIES configuration",
      trustProxyHeaders,
      publicOrigin: parsedPublicOrigin,
      trustedProxies: [],
    };
  }

  if (trustProxyHeaders) {
    if (!parsedPublicOrigin) {
      return {
        valid: false,
        reason: "Trusted proxy mode requires MERCHANTOP_PUBLIC_ORIGIN",
        trustProxyHeaders,
        publicOrigin: null,
        trustedProxies: parsedProxies.cidrs,
      };
    }
    if (parsedProxies.cidrs.length === 0) {
      return {
        valid: false,
        reason: "Trusted proxy mode requires MERCHANTOP_TRUSTED_PROXIES",
        trustProxyHeaders,
        publicOrigin: parsedPublicOrigin,
        trustedProxies: [],
      };
    }
  }

  return {
    valid: true,
    trustProxyHeaders,
    publicOrigin: parsedPublicOrigin,
    trustedProxies: parsedProxies.cidrs,
  };
}
