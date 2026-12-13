import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  getDiagnostics,
  getLowStock,
  getOrder,
  getOrders,
  getProduct,
  searchProducts,
} from "@/lib/api";
import { createSessionToken, SESSION_COOKIE_NAME } from "@/lib/session";

const mockCookieJar = new Map<string, string>();
vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (name: string) => {
      const value = mockCookieJar.get(name);
      return value !== undefined ? { name, value } : undefined;
    },
  }),
}));

describe("FE-03 & ONB-01 Server API Security, Guards, & Diagnostics", () => {
  beforeEach(async () => {
    vi.stubEnv("MERCHANTOP_SESSION_SECRET", "s".repeat(64));
    vi.stubEnv("MERCHANTOP_INTERNAL_API_KEY", "secret-internal-key-do-not-leak");
    vi.stubEnv("BACKEND_URL", "http://127.0.0.1:8000");
    mockCookieJar.clear();
    const token = await createSessionToken();
    if (token) {
      mockCookieJar.set(SESSION_COOKIE_NAME, token);
    }
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    mockCookieJar.clear();
  });

  it("blocks protected server-side data calls when session cookie is missing", async () => {
    mockCookieJar.clear();
    const fetchSpy = vi.spyOn(globalThis, "fetch");

    const ordersRes = await getOrders(1);
    const diagRes = await getDiagnostics();

    expect(ordersRes.status).toBe(401);
    expect(diagRes.status).toBe(401);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("rejects invalid order/product IDs locally before calling fetch", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");

    for (const badId of ["0", "-5", "1.5", "abc", "../etc/passwd", "999999999999"]) {
      const r1 = await getOrder(badId);
      const r2 = await getProduct(badId);
      expect(r1.status).toBe(400);
      expect(r2.status).toBe(400);
    }
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("encodes search query and clamps threshold safely without leaking raw secrets", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ items: [], page: 1, per_page: 10 }), {
        status: 200,
        headers: { "content-type": "application/json", "X-Request-ID": "req-123" },
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    await searchProducts("mug & tea", 2);
    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      "http://127.0.0.1:8000/api/products?page=2&per_page=10&query=mug+%26+tea"
    );

    await getLowStock(250);
    expect(fetchMock.mock.calls[1]?.[0]).toBe(
      "http://127.0.0.1:8000/api/products/low-stock?threshold=100"
    );

    await getLowStock(-10);
    expect(fetchMock.mock.calls[2]?.[0]).toBe(
      "http://127.0.0.1:8000/api/products/low-stock?threshold=0"
    );
  });

  it("sanitizes JSON and raw HTML backend error responses without leaking internal keys or raw payloads", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            code: "UPSTREAM_AUTH_FAILED",
            message: "WooCommerce error with ck_secret_leak",
            request_id: "req-auth-502",
          }),
          { status: 502, headers: { "content-type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response("<html><body><script>alert(1)</script>Bad Gateway</body></html>", {
          status: 502,
          headers: { "content-type": "text/html", "X-Request-ID": "req-html-502" },
        })
      );
    vi.stubGlobal("fetch", fetchMock);

    const resJson = await getOrder("42");
    expect(resJson.status).toBe(502);
    expect(resJson.code).toBe("UPSTREAM_AUTH_FAILED");
    expect(resJson.requestId).toBe("req-auth-502");
    expect(resJson.error).toBe("WooCommerce rejected the configured API credentials.");
    expect(JSON.stringify(resJson)).not.toContain("ck_secret_leak");
    expect(JSON.stringify(resJson)).not.toContain("secret-internal-key-do-not-leak");

    const resHtml = await getOrder("43");
    expect(resHtml.status).toBe(502);
    expect(resHtml.requestId).toBe("req-html-502");
    expect(resHtml.error).toBe("Unable to connect to the WooCommerce store.");
    expect(JSON.stringify(resHtml)).not.toContain("<script>");
  });

  it("distinguishes internal backend 401 from WooCommerce upstream 502 and covers all diagnostic branches", async () => {
    // 1. Healthy + Ready + WooCommerce Connected + MCP 401
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/health")) {
          return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
        }
        if (url.endsWith("/ready")) {
          return new Response(JSON.stringify({ status: "ready", reason: null }), {
            status: 200,
          });
        }
        if (url.includes("/api/orders")) {
          return new Response(JSON.stringify({ items: [], page: 1, per_page: 1 }), {
            status: 200,
          });
        }
        return new Response(JSON.stringify({ code: "UNAUTHORIZED" }), {
          status: 401,
        });
      })
    );

    const okDiag = await getDiagnostics();
    expect(okDiag.status).toBe(200);
    expect(okDiag.data?.liveness.state).toBe("reachable");
    expect(okDiag.data?.readiness.state).toBe("ready");
    expect(okDiag.data?.woocommerce.state).toBe("connected");
    expect(okDiag.data?.mcp.state).toBe("auth_required");
    expect(okDiag.data?.mcp.summary).toContain("token configuration status is unknown");
    expect(JSON.stringify(okDiag.data)).not.toContain("secret-internal-key-do-not-leak");

    // 2. Internal backend 401 vs WooCommerce 502 must produce DISTINCT states & explanations
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/health")) {
          return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
        }
        if (url.endsWith("/ready")) {
          return new Response(JSON.stringify({ status: "ready", reason: null }), {
            status: 200,
          });
        }
        if (url.includes("/api/orders")) {
          return new Response(JSON.stringify({ code: "UNAUTHORIZED" }), {
            status: 401,
            headers: { "X-Request-ID": "req-internal-401" },
          });
        }
        return new Response(null, { status: 429 });
      })
    );

    const internalAuthDiag = await getDiagnostics();
    expect(internalAuthDiag.data?.woocommerce.state).toBe("backend_auth_failed");
    expect(internalAuthDiag.data?.woocommerce.summary).toContain("internal authentication failed (HTTP 401)");
    expect(internalAuthDiag.data?.woocommerce.summary).not.toContain("WooCommerce rejected");
    expect(internalAuthDiag.data?.mcp.state).toBe("rate_limited");

    // 3. Ready=503 + WooCommerce 502 upstream auth failure + MCP 500
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/health")) {
          return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
        }
        if (url.endsWith("/ready")) {
          return new Response(
            JSON.stringify({
              status: "not_ready",
              reason: "WooCommerce store URL is not configured.",
            }),
            { status: 503 }
          );
        }
        if (url.includes("/api/orders")) {
          return new Response(
            JSON.stringify({
              code: "UPSTREAM_AUTH_FAILED",
              message: "Bad ck_live_token",
              request_id: "req-wc-502",
            }),
            { status: 502 }
          );
        }
        return new Response(null, { status: 500 });
      })
    );

    const warnDiag = await getDiagnostics();
    expect(warnDiag.data?.readiness.state).toBe("not_ready");
    expect(warnDiag.data?.woocommerce.state).toBe("auth_failed");
    expect(warnDiag.data?.woocommerce.summary).toContain("WooCommerce rejected");
    expect(warnDiag.data?.mcp.state).toBe("unavailable");
    expect(JSON.stringify(warnDiag.data)).not.toContain("ck_live_token");

    // 4. WooCommerce 503 misconfigured & 504 timeout & 429 rate limited + MCP 200 reachable
    for (const [wcStatus, wcCode, expectedState] of [
      [503, "CONFIGURATION_ERROR", "misconfigured"],
      [504, "UPSTREAM_TIMEOUT", "timeout"],
      [429, "UPSTREAM_RATE_LIMIT", "rate_limited"],
    ] as const) {
      vi.stubGlobal(
        "fetch",
        vi.fn(async (input: RequestInfo | URL) => {
          const url = String(input);
          if (url.endsWith("/health")) {
            return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
          }
          if (url.endsWith("/ready")) {
            return new Response(JSON.stringify({ status: "ready", reason: null }), { status: 200 });
          }
          if (url.includes("/api/orders")) {
            return new Response(JSON.stringify({ code: wcCode }), { status: wcStatus });
          }
          return new Response(JSON.stringify({ ok: true }), { status: 200 });
        })
      );

      const branchDiag = await getDiagnostics();
      expect(branchDiag.data?.woocommerce.state).toBe(expectedState);
      expect(branchDiag.data?.mcp.state).toBe("reachable");
    }

    // 5. Backend offline / network rejection
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("ECONNREFUSED")));
    const downDiag = await getDiagnostics();
    expect(downDiag.data?.liveness.state).toBe("unavailable");
    expect(downDiag.data?.readiness.state).toBe("unavailable");
    expect(downDiag.data?.woocommerce.state).toBe("unavailable");
    expect(downDiag.data?.mcp.state).toBe("unavailable");
  });
});
