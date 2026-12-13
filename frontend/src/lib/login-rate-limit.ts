import "server-only";
import type { NextRequest } from "next/server";
import {
  isIpInTrustedProxies,
  loadTrustedProxyConfig,
  normalizeIpAddress,
} from "./trusted-proxy";

const MAX_FAILED_ATTEMPTS = 5;
const WINDOW_MS = 15 * 60 * 1000; // 15 minutes

export class InMemoryLoginRateLimiter {
  private readonly failures = new Map<string, number[]>();
  private lastPruneMs = Date.now();

  constructor(
    private readonly maxAttempts: number = MAX_FAILED_ATTEMPTS,
    private readonly windowMs: number = WINDOW_MS
  ) {}

  pruneStale(nowMs: number = Date.now()): void {
    const cutoff = nowMs - this.windowMs;
    for (const [key, timestamps] of this.failures.entries()) {
      if (timestamps.length === 0 || timestamps[timestamps.length - 1] <= cutoff) {
        this.failures.delete(key);
      }
    }
    this.lastPruneMs = nowMs;
  }

  isBlocked(
    clientKey: string,
    nowMs: number = Date.now()
  ): { blocked: boolean; retryAfterSeconds: number } {
    if (nowMs - this.lastPruneMs >= Math.min(this.windowMs, 60_000)) {
      this.pruneStale(nowMs);
    }
    const cutoff = nowMs - this.windowMs;
    const active = (this.failures.get(clientKey) ?? []).filter((ts) => ts > cutoff);
    if (active.length === 0) {
      this.failures.delete(clientKey);
      return { blocked: false, retryAfterSeconds: 0 };
    }
    this.failures.set(clientKey, active);
    if (active.length >= this.maxAttempts) {
      const retryMs = Math.max(1000, active[0] + this.windowMs - nowMs);
      return { blocked: true, retryAfterSeconds: Math.ceil(retryMs / 1000) };
    }
    return { blocked: false, retryAfterSeconds: 0 };
  }

  recordFailure(clientKey: string, nowMs: number = Date.now()): void {
    const cutoff = nowMs - this.windowMs;
    const active = (this.failures.get(clientKey) ?? []).filter((ts) => ts > cutoff);
    active.push(nowMs);
    this.failures.set(clientKey, active);
  }

  clear(clientKey?: string): void {
    if (clientKey) {
      this.failures.delete(clientKey);
    } else {
      this.failures.clear();
    }
  }

  bucketCount(): number {
    return this.failures.size;
  }
}

export const loginRateLimiter = new InMemoryLoginRateLimiter();

/**
 * Resolve a rate-limit bucket key without ever trusting spoofable headers.
 *
 * Standard Next.js App Router `NextRequest` objects do not expose the underlying
 * TCP socket peer address (`peerIp`). Unless a verified `peerIp` is supplied by
 * a trusted runtime adapter AND matches `MERCHANTOP_TRUSTED_PROXIES`,
 * `X-Forwarded-For` is ignored completely and login attempts fall back to a
 * canonical single-bucket key so attackers cannot mint unlimited buckets via
 * spoofed `X-Forwarded-For` or `Host` headers.
 */
export function resolveLoginClientKey(
  request: NextRequest,
  peerIp?: string | null
): string {
  const normalizedPeer = normalizeIpAddress(peerIp);
  const config = loadTrustedProxyConfig();

  if (!normalizedPeer) {
    return "fallback:unverified-peer";
  }

  if (
    !config.valid ||
    !config.trustProxyHeaders ||
    config.trustedProxies.length === 0
  ) {
    return `peer:${normalizedPeer.canonical}`;
  }

  if (!isIpInTrustedProxies(normalizedPeer.canonical, config.trustedProxies)) {
    return `peer:${normalizedPeer.canonical}`;
  }

  const xffValues = request.headers.get("x-forwarded-for");
  if (!xffValues) {
    return `peer:${normalizedPeer.canonical}`;
  }

  const hops = xffValues.split(",").map((part) => part.trim());
  if (hops.length === 0 || hops.some((hop) => !hop)) {
    return `peer:${normalizedPeer.canonical}`;
  }

  for (let i = hops.length - 1; i >= 0; i -= 1) {
    const hopIp = normalizeIpAddress(hops[i]);
    if (!hopIp) {
      // Malformed hop invalidates forwarded chain; fall back safely to peer IP.
      return `peer:${normalizedPeer.canonical}`;
    }
    if (!isIpInTrustedProxies(hopIp.canonical, config.trustedProxies)) {
      return `ip:${hopIp.canonical}`;
    }
  }

  // All X-Forwarded-For hops belonged to trusted proxies.
  return `peer:${normalizedPeer.canonical}`;
}
