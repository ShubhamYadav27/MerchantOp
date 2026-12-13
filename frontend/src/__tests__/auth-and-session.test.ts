import { randomBytes, scryptSync } from "node:crypto";
import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { POST as loginPost } from "@/app/api/auth/login/route";
import { POST as logoutPost } from "@/app/api/auth/logout/route";
import { GET as diagnosticsGet } from "@/app/api/diagnostics/route";
import { parseScryptHash, verifyPassword } from "@/lib/auth-password";
import {
  InMemoryLoginRateLimiter,
  loginRateLimiter,
  resolveLoginClientKey,
} from "@/lib/login-rate-limit";
import {
  DEFAULT_SESSION_TTL_SECONDS,
  SESSION_COOKIE_NAME,
  createSessionToken,
  getSessionTtlSeconds,
  verifySessionToken,
} from "@/lib/session";
import { parseTrustedProxies } from "@/lib/trusted-proxy";
import { proxy } from "@/proxy";

const PRIMARY_SECRET = "a".repeat(64);
const SECONDARY_SECRET = "b".repeat(64);

function makeTestHash(password: string): string {
  const salt = randomBytes(16);
  const derived = scryptSync(password, salt, 64, { N: 16384, r: 8, p: 1 });
  return `v1$scrypt$16384$8$1$${salt.toString("hex")}$${derived.toString("hex")}`;
}

async function signRawTestToken(
  versionPart: string,
  payloadBase64Url: string,
  secret: string
): Promise<string> {
  const signingInput = `${versionPart}.${payloadBase64Url}`;
  const key = await globalThis.crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const sig = await globalThis.crypto.subtle.sign(
    "HMAC",
    key,
    new TextEncoder().encode(signingInput)
  );
  let bin = "";
  for (const b of new Uint8Array(sig)) {
    bin += String.fromCharCode(b);
  }
  const sigPart = btoa(bin)
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
  return `${signingInput}.${sigPart}`;
}

function encodeBase64UrlText(text: string): string {
  return Buffer.from(text, "utf8")
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

const VALID_PASSWORD = "Correct-Horse-Battery-Staple-99!";
const VALID_HASH = makeTestHash(VALID_PASSWORD);

const mockCookieJar = new Map<string, string>();
vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (name: string) => {
      const value = mockCookieJar.get(name);
      return value !== undefined ? { name, value } : undefined;
    },
  }),
}));

describe("FE-01 Password Hashing, Session Signing, CSRF, Proxy & Rate Limiting", () => {
  beforeEach(() => {
    vi.stubEnv("NODE_ENV", "test");
    vi.stubEnv("MERCHANTOP_ADMIN_PASSWORD_HASH", VALID_HASH);
    vi.stubEnv("MERCHANTOP_SESSION_SECRET", PRIMARY_SECRET);
    vi.stubEnv("MERCHANTOP_SESSION_SECRET_SECONDARY", "");
    vi.stubEnv("MERCHANTOP_SESSION_TTL_SECONDS", "");
    vi.stubEnv("MERCHANTOP_COOKIE_SECURE", "");
    vi.stubEnv("MERCHANTOP_TRUST_PROXY_HEADERS", "");
    vi.stubEnv("MERCHANTOP_TRUSTED_PROXIES", "");
    vi.stubEnv("MERCHANTOP_PUBLIC_ORIGIN", "");
    mockCookieJar.clear();
    loginRateLimiter.clear();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    mockCookieJar.clear();
    loginRateLimiter.clear();
  });

  it("verifies valid passwords and rejects invalid, weak, or excessive-memory scrypt hashes", () => {
    expect(verifyPassword(VALID_PASSWORD, VALID_HASH)).toBe(true);
    expect(verifyPassword("wrong-password", VALID_HASH)).toBe(false);
    expect(verifyPassword(VALID_PASSWORD, "")).toBe(false);
    expect(verifyPassword(VALID_PASSWORD, "sha256$deadbeef")).toBe(false);
    expect(parseScryptHash("v1$scrypt$2$8$1$00$00")).toBeNull();
    expect(parseScryptHash("v1$scrypt$16384$7$1$00112233445566778899aabbccddeeff$" + "00".repeat(64))).toBeNull();
    expect(parseScryptHash("v1$scrypt$16384$8$0$00112233445566778899aabbccddeeff$" + "00".repeat(64))).toBeNull();
    expect(parseScryptHash("v1$scrypt$20000$8$1$00112233445566778899aabbccddeeff$" + "00".repeat(64))).toBeNull();
    expect(parseScryptHash("v1$scrypt$1048576$32$1$00112233445566778899aabbccddeeff$" + "00".repeat(64))).toBeNull();
    expect(parseScryptHash("v1$scrypt$16384$8$1$short$short")).toBeNull();
  });

  it("signs with primary secret, supports secondary rotation, and rejects tampered, malformed, unsupported-version, or expired cookies", async () => {
    const now = 1_700_000_000;
    const token = await createSessionToken(now);
    expect(token).toBeTruthy();

    const verifiedPrimary = await verifySessionToken(token, now + 10);
    expect(verifiedPrimary).not.toBeNull();
    expect(verifiedPrimary?.v).toBe(1);

    // Tampered signature rejected
    const parts = token!.split(".");
    const tampered = `${parts[0]}.${parts[1]}.${parts[2].slice(0, -2)}AA`;
    expect(await verifySessionToken(tampered, now + 10)).toBeNull();

    // Unsupported version (even validly signed) rejected
    const v2Token = await signRawTestToken("v2", parts[1], PRIMARY_SECRET);
    expect(await verifySessionToken(v2Token, now + 10)).toBeNull();

    // Malformed cookie segment counts rejected
    expect(await verifySessionToken("single-segment", now + 10)).toBeNull();
    expect(await verifySessionToken("v1.two-segments", now + 10)).toBeNull();
    expect(await verifySessionToken("v1.a.b.c", now + 10)).toBeNull();

    // Validly signed non-base64url or malformed-JSON payload rejected safely
    const badB64Token = await signRawTestToken("v1", "not+valid/base64url==", PRIMARY_SECRET);
    expect(await verifySessionToken(badB64Token, now + 10)).toBeNull();

    const badJsonToken = await signRawTestToken(
      "v1",
      encodeBase64UrlText("{not-json"),
      PRIMARY_SECRET
    );
    expect(await verifySessionToken(badJsonToken, now + 10)).toBeNull();

    // Validly signed payload with exp <= iat rejected
    const badRangeToken = await signRawTestToken(
      "v1",
      encodeBase64UrlText(
        JSON.stringify({ v: 1, iat: now, exp: now, sid: "a".repeat(20) })
      ),
      PRIMARY_SECRET
    );
    expect(await verifySessionToken(badRangeToken, now - 10)).toBeNull();

    // Expired token rejected
    expect(await verifySessionToken(token, now + 9 * 3600)).toBeNull();

    // Future-issued token rejected
    const futureToken = await createSessionToken(now + 120);
    expect(await verifySessionToken(futureToken, now)).toBeNull();

    // Rotation: primary signs new cookies; secondary verifies older cookies
    vi.stubEnv("MERCHANTOP_SESSION_SECRET", SECONDARY_SECRET);
    vi.stubEnv("MERCHANTOP_SESSION_SECRET_SECONDARY", PRIMARY_SECRET);
    expect(await verifySessionToken(token, now + 10)).not.toBeNull();
    const rotatedToken = await createSessionToken(now + 20);
    expect(rotatedToken).toBeTruthy();
    vi.stubEnv("MERCHANTOP_SESSION_SECRET_SECONDARY", "");
    expect(await verifySessionToken(rotatedToken, now + 25)).not.toBeNull();
    expect(await verifySessionToken(token, now + 25)).toBeNull();

    // Missing/weak secret fails closed
    vi.stubEnv("MERCHANTOP_SESSION_SECRET", "too-short");
    expect(await createSessionToken(now)).toBeNull();
    expect(await verifySessionToken(token, now + 10)).toBeNull();
  });

  it("enforces consistent session TTL bounds across token expiry and login cookie Max-Age", async () => {
    expect(getSessionTtlSeconds()).toBe(DEFAULT_SESSION_TTL_SECONDS);

    vi.stubEnv("MERCHANTOP_SESSION_TTL_SECONDS", "3600");
    expect(getSessionTtlSeconds()).toBe(3600);

    for (const invalidTtl of ["120.5", "-100", "NaN", "abc", "10", "99999999", "1e4"]) {
      vi.stubEnv("MERCHANTOP_SESSION_TTL_SECONDS", invalidTtl);
      expect(getSessionTtlSeconds()).toBe(DEFAULT_SESSION_TTL_SECONDS);
    }

    // Verify login response Max-Age matches created token (exp - iat) even for out-of-range TTLs
    vi.stubEnv("MERCHANTOP_SESSION_TTL_SECONDS", "99999999");
    const loginRes = await loginPost(
      new NextRequest("http://localhost:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "localhost:3000",
          origin: "http://localhost:3000",
        },
        body: JSON.stringify({ password: VALID_PASSWORD }),
      })
    );
    expect(loginRes.status).toBe(200);
    const setCookie = loginRes.headers.get("set-cookie") || "";
    expect(setCookie).toContain(`Max-Age=${DEFAULT_SESSION_TTL_SECONDS}`);
    const match = setCookie.match(/merchantop_session=([^;]+)/);
    expect(match?.[1]).toBeTruthy();
    const payload = await verifySessionToken(match![1]);
    expect(payload).not.toBeNull();
    expect(payload!.exp - payload!.iat).toBe(DEFAULT_SESSION_TTL_SECONDS);
  });

  it("sets production Secure flag on login/logout cookies and honors MERCHANTOP_COOKIE_SECURE", async () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("MERCHANTOP_COOKIE_SECURE", "");

    const prodLogin = await loginPost(
      new NextRequest("https://app.example.com/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "app.example.com",
          origin: "https://app.example.com",
        },
        body: JSON.stringify({ password: VALID_PASSWORD }),
      })
    );
    expect(prodLogin.status).toBe(200);
    const prodCookie = prodLogin.headers.get("set-cookie") || "";
    expect(prodCookie).toContain("HttpOnly");
    expect(prodCookie).toContain("Secure");
    expect(prodCookie.toLowerCase()).toContain("samesite=lax");
    expect(prodCookie).toContain("Path=/");

    const prodLogout = await logoutPost(
      new NextRequest("https://app.example.com/api/auth/logout", {
        method: "POST",
        headers: {
          host: "app.example.com",
          origin: "https://app.example.com",
        },
      })
    );
    expect(prodLogout.status).toBe(200);
    const clearedProd = prodLogout.headers.get("set-cookie") || "";
    expect(clearedProd).toContain("HttpOnly");
    expect(clearedProd).toContain("Secure");
    expect(clearedProd.toLowerCase()).toContain("samesite=lax");
    expect(clearedProd).toContain("Path=/");
    expect(clearedProd).toContain("Max-Age=0");
    expect(clearedProd).toContain("Expires=Thu, 01 Jan 1970 00:00:00 GMT");

    // Override MERCHANTOP_COOKIE_SECURE=false disables Secure for local HTTP testing
    vi.stubEnv("MERCHANTOP_COOKIE_SECURE", "false");
    const overrideFalse = await loginPost(
      new NextRequest("http://localhost:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "localhost:3000",
          origin: "http://localhost:3000",
        },
        body: JSON.stringify({ password: VALID_PASSWORD }),
      })
    );
    expect(overrideFalse.headers.get("set-cookie") || "").not.toContain("Secure");
  });

  it("handles fail-closed auth, CSRF origin checks, and trusted-proxy configuration safely", async () => {
    // Wrong password returns generic 401
    const resBadPwd = await loginPost(
      new NextRequest("http://localhost:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "localhost:3000",
          origin: "http://localhost:3000",
        },
        body: JSON.stringify({ password: "wrong" }),
      })
    );
    expect(resBadPwd.status).toBe(401);
    expect(await resBadPwd.json()).toEqual({ error: "Invalid credentials." });

    // Missing hash returns identical generic 401
    vi.stubEnv("MERCHANTOP_ADMIN_PASSWORD_HASH", "");
    const resNoHash = await loginPost(
      new NextRequest("http://localhost:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "localhost:3000",
          origin: "http://localhost:3000",
        },
        body: JSON.stringify({ password: VALID_PASSWORD }),
      })
    );
    expect(resNoHash.status).toBe(401);
    expect(await resNoHash.json()).toEqual({ error: "Invalid credentials." });
    vi.stubEnv("MERCHANTOP_ADMIN_PASSWORD_HASH", VALID_HASH);

    // CSRF rejection cases on login and logout
    const badHeadersList: Record<string, string>[] = [
      { host: "localhost:3000" },
      { host: "localhost:3000", origin: "https://evil.example" },
      { host: "localhost:3000", origin: "http://otherhost:3000" },
      { host: "localhost:3000", origin: "not-a-valid-origin" },
      {
        host: "localhost:3000",
        origin: "https://spoofed.example",
        "x-forwarded-host": "spoofed.example",
        "x-forwarded-proto": "https",
      },
    ];
    for (const badHeaders of badHeadersList) {
      const csrfLogin = await loginPost(
        new NextRequest("http://localhost:3000/api/auth/login", {
          method: "POST",
          headers: { "content-type": "application/json", ...badHeaders },
          body: JSON.stringify({ password: VALID_PASSWORD }),
        })
      );
      expect(csrfLogin.status).toBe(403);

      const csrfLogout = await logoutPost(
        new NextRequest("http://localhost:3000/api/auth/logout", {
          method: "POST",
          headers: badHeaders,
        })
      );
      expect(csrfLogout.status).toBe(403);
    }

    // Trusted proxy enabled WITHOUT MERCHANTOP_PUBLIC_ORIGIN / MERCHANTOP_TRUSTED_PROXIES fails closed (403)
    vi.stubEnv("MERCHANTOP_TRUST_PROXY_HEADERS", "true");
    vi.stubEnv("MERCHANTOP_PUBLIC_ORIGIN", "");
    vi.stubEnv("MERCHANTOP_TRUSTED_PROXIES", "");
    const incompleteProxy = await loginPost(
      new NextRequest("http://localhost:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "localhost:3000",
          origin: "https://spoofed.example",
          "x-forwarded-host": "spoofed.example",
          "x-forwarded-proto": "https",
        },
        body: JSON.stringify({ password: VALID_PASSWORD }),
      })
    );
    expect(incompleteProxy.status).toBe(403);

    // Invalid proxy CIDR fails closed (403)
    vi.stubEnv("MERCHANTOP_PUBLIC_ORIGIN", "https://merchant.example.com");
    vi.stubEnv("MERCHANTOP_TRUSTED_PROXIES", "not-a-cidr,10.0.0.0/99");
    expect(parseTrustedProxies("not-a-cidr").valid).toBe(false);
    expect(parseTrustedProxies("10.0.0.0/99").valid).toBe(false);
    const badCidrRes = await loginPost(
      new NextRequest("http://localhost:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "merchant.example.com",
          origin: "https://merchant.example.com",
        },
        body: JSON.stringify({ password: VALID_PASSWORD }),
      })
    );
    expect(badCidrRes.status).toBe(403);

    // Valid trusted proxy config enforces canonical MERCHANTOP_PUBLIC_ORIGIN and ignores forwarded override
    vi.stubEnv("MERCHANTOP_TRUSTED_PROXIES", "127.0.0.1/32,10.0.0.0/8");
    const validPublicRes = await loginPost(
      new NextRequest("http://127.0.0.1:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "127.0.0.1:3000",
          origin: "https://merchant.example.com",
          "x-forwarded-host": "attacker.example.com",
          "x-forwarded-proto": "http",
        },
        body: JSON.stringify({ password: VALID_PASSWORD }),
      })
    );
    expect(validPublicRes.status).toBe(200);

    const overrideAttempt = await loginPost(
      new NextRequest("http://127.0.0.1:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "attacker.example.com",
          origin: "https://attacker.example.com",
          "x-forwarded-host": "attacker.example.com",
          "x-forwarded-proto": "https",
        },
        body: JSON.stringify({ password: VALID_PASSWORD }),
      })
    );
    expect(overrideAttempt.status).toBe(403);
  });

  it("rate-limits failed logins, enforces trusted-proxy XFF extraction, cleans stale buckets, and clears on success", async () => {
    // 1. In standard NextRequest (no socket peer IP), spoofed XFF cannot mint new identities
    const reqSpoofA = new NextRequest("http://localhost:3000/api/auth/login", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        host: "localhost:3000",
        origin: "http://localhost:3000",
        "x-forwarded-for": "1.1.1.1",
      },
    });
    const reqSpoofB = new NextRequest("http://localhost:3000/api/auth/login", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        host: "other-host-spoof.local",
        origin: "http://localhost:3000",
        "x-forwarded-for": "2.2.2.2",
      },
    });
    expect(resolveLoginClientKey(reqSpoofA)).toBe("fallback:unverified-peer");
    expect(resolveLoginClientKey(reqSpoofB)).toBe("fallback:unverified-peer");

    // 2. Trusted-proxy right-to-left chain resolution vs direct untrusted peer
    vi.stubEnv("MERCHANTOP_TRUST_PROXY_HEADERS", "true");
    vi.stubEnv("MERCHANTOP_PUBLIC_ORIGIN", "https://merchant.example.com");
    vi.stubEnv("MERCHANTOP_TRUSTED_PROXIES", "10.0.0.0/8,127.0.0.1/32");

    const xffReq = new NextRequest("http://127.0.0.1:3000/api/auth/login", {
      method: "POST",
      headers: {
        "x-forwarded-for": "9.9.9.9, 203.0.113.45, 10.0.0.5",
      },
    });
    // Verified trusted proxy peer strips trusted hops right-to-left -> 203.0.113.45 (not spoofed leftmost 9.9.9.9)
    expect(resolveLoginClientKey(xffReq, "10.0.0.2")).toBe("ip:203.0.113.45");
    // Untrusted direct peer cannot spoof XFF
    expect(resolveLoginClientKey(xffReq, "198.51.100.77")).toBe("peer:198.51.100.77");
    // Proxy trust disabled ignores XFF even from 10.0.0.2
    vi.stubEnv("MERCHANTOP_TRUST_PROXY_HEADERS", "false");
    expect(resolveLoginClientKey(xffReq, "10.0.0.2")).toBe("peer:10.0.0.2");

    // 3. Successful login clears previous failure counter
    vi.stubEnv("MERCHANTOP_TRUST_PROXY_HEADERS", "");
    vi.stubEnv("MERCHANTOP_PUBLIC_ORIGIN", "");
    vi.stubEnv("MERCHANTOP_TRUSTED_PROXIES", "");
    for (let i = 0; i < 4; i += 1) {
      const failRes = await loginPost(
        new NextRequest("http://localhost:3000/api/auth/login", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            host: "localhost:3000",
            origin: "http://localhost:3000",
          },
          body: JSON.stringify({ password: "bad-password" }),
        })
      );
      expect(failRes.status).toBe(401);
    }

    const okRes = await loginPost(
      new NextRequest("http://localhost:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "localhost:3000",
          origin: "http://localhost:3000",
        },
        body: JSON.stringify({ password: VALID_PASSWORD }),
      })
    );
    expect(okRes.status).toBe(200);

    // 5 fresh failures after clear -> 401 x5, 6th -> 429
    for (let i = 0; i < 5; i += 1) {
      const res = await loginPost(
        new NextRequest("http://localhost:3000/api/auth/login", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            host: "localhost:3000",
            origin: "http://localhost:3000",
          },
          body: JSON.stringify({ password: "bad-password" }),
        })
      );
      expect(res.status).toBe(401);
    }

    const blocked = await loginPost(
      new NextRequest("http://localhost:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          host: "localhost:3000",
          origin: "http://localhost:3000",
          "x-forwarded-for": "8.8.8.8",
        },
        body: JSON.stringify({ password: VALID_PASSWORD }),
      })
    );
    expect(blocked.status).toBe(429);
    expect(Number(blocked.headers.get("Retry-After"))).toBeGreaterThanOrEqual(1);

    // 4. Deterministic window expiration & stale bucket pruning
    const limiter = new InMemoryLoginRateLimiter(5, 60_000);
    const t0 = 1_000_000;
    for (let i = 0; i < 5; i += 1) {
      limiter.recordFailure("ip:198.51.100.10", t0 + i * 100);
    }
    expect(limiter.isBlocked("ip:198.51.100.10", t0 + 1000).blocked).toBe(true);
    expect(limiter.isBlocked("ip:198.51.100.10", t0 + 60_500).blocked).toBe(false);
    expect(limiter.bucketCount()).toBe(0);

    limiter.recordFailure("ip:198.51.100.20", t0);
    expect(limiter.bucketCount()).toBe(1);
    limiter.pruneStale(t0 + 61_000);
    expect(limiter.bucketCount()).toBe(0);
  });

  it("protects /api/* paths resembling static assets, keeps real static assets open, and enforces page auth", async () => {
    for (const protectedPath of [
      "/",
      "/orders",
      "/orders/12",
      "/products",
      "/products/5",
      "/products/low-stock",
      "/mcp-tools",
      "/security",
    ]) {
      const res = await proxy(new NextRequest(`http://localhost:3000${protectedPath}`));
      expect(res.status).toBe(307);
      expect(res.headers.get("location")).toBe("http://localhost:3000/login");
    }

    // API paths ending with static extensions must NEVER bypass auth
    for (const deceptiveApiPath of [
      "/api/diagnostics",
      "/api/diagnostics.txt",
      "/api/orders/1.js",
      "/api/secret.css",
    ]) {
      const unauthApi = await proxy(
        new NextRequest(`http://localhost:3000${deceptiveApiPath}`)
      );
      expect(unauthApi.status).toBe(401);
    }

    // Genuine Next.js static paths and /login remain accessible
    for (const staticPath of [
      "/_next/static/chunks/main.js",
      "/favicon.ico",
      "/robots.txt",
      "/logo.png",
      "/login",
    ]) {
      const publicRes = await proxy(new NextRequest(`http://localhost:3000${staticPath}`));
      expect(publicRes.status).toBe(200);
    }

    // Direct Route Handler check without session -> 401
    const handlerNoSession = await diagnosticsGet();
    expect(handlerNoSession.status).toBe(401);

    // Authenticated request passes proxy
    const validToken = await createSessionToken();
    const authRes = await proxy(
      new NextRequest("http://localhost:3000/orders", {
        headers: { cookie: `${SESSION_COOKIE_NAME}=${validToken}` },
      })
    );
    expect(authRes.status).toBe(200);
  });
});
