import "server-only";
import type { NextRequest } from "next/server";
import { loadTrustedProxyConfig } from "./trusted-proxy";

const SAFE_HOST_PATTERN =
  /^(?:\[[0-9a-fA-F:]+\]|[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)(?::\d{1,5})?$/;

export interface CsrfValidationResult {
  ok: boolean;
  reason?: string;
}

function isValidHostHeader(host: string): boolean {
  if (!host || host.includes(",") || /\s/.test(host)) {
    return false;
  }
  if (host.includes("@") || host.includes("/") || host.includes("?") || host.includes("#")) {
    return false;
  }
  if (!SAFE_HOST_PATTERN.test(host)) {
    return false;
  }
  try {
    const parsed = new URL(`http://${host}`);
    if (parsed.port) {
      const portNum = Number(parsed.port);
      if (!Number.isInteger(portNum) || portNum < 1 || portNum > 65535) {
        return false;
      }
    }
    return parsed.host.toLowerCase() === host.toLowerCase();
  } catch {
    return false;
  }
}

export function validateSameOriginPost(request: NextRequest): CsrfValidationResult {
  const originHeader = request.headers.get("origin")?.trim() ?? "";
  if (!originHeader) {
    return { ok: false, reason: "Missing Origin header" };
  }

  let originUrl: URL;
  try {
    originUrl = new URL(originHeader);
  } catch {
    return { ok: false, reason: "Invalid Origin header" };
  }

  if (
    (originUrl.protocol !== "http:" && originUrl.protocol !== "https:") ||
    originUrl.username !== "" ||
    originUrl.password !== "" ||
    originUrl.origin === "null" ||
    originUrl.origin.toLowerCase() !== originHeader.toLowerCase()
  ) {
    return { ok: false, reason: "Invalid Origin structure" };
  }

  const hostHeader = request.headers.get("host")?.trim() ?? "";
  if (!isValidHostHeader(hostHeader)) {
    return { ok: false, reason: "Invalid Host header" };
  }

  const proxyConfig = loadTrustedProxyConfig();
  if (!proxyConfig.valid) {
    return { ok: false, reason: proxyConfig.reason || "Invalid proxy configuration" };
  }

  // Always enforce explicit canonical public origin when configured; never allow
  // X-Forwarded-Host / X-Forwarded-Proto or Host headers to override it.
  if (proxyConfig.publicOrigin) {
    if (originUrl.origin.toLowerCase() !== proxyConfig.publicOrigin) {
      return { ok: false, reason: "Cross-origin request rejected" };
    }
    return { ok: true };
  }

  // In Next.js App Router, NextRequest cannot authenticate the TCP socket peer.
  // Therefore X-Forwarded-Host and X-Forwarded-Proto are NEVER trusted for CSRF;
  // direct deployments must match the request scheme and validated Host header.
  const proto = request.nextUrl.protocol;
  if (proto !== "http:" && proto !== "https:") {
    return { ok: false, reason: "Unable to resolve request origin" };
  }

  const expectedOrigin = `${proto}//${hostHeader.toLowerCase()}`;
  if (originUrl.origin.toLowerCase() !== expectedOrigin) {
    return { ok: false, reason: "Cross-origin request rejected" };
  }

  return { ok: true };
}
