import "server-only";
import { getCurrentSession } from "./auth";
import type {
  ApiResult,
  DiagnosticCheck,
  DiagnosticsReport,
  LowStockResponse,
  Order,
  OrderSummary,
  PaginatedResponse,
  Product,
  ProductSummary,
} from "./types";
import { clampThreshold, parsePositiveIntId } from "./validation";

const DEFAULT_BACKEND_URL = "http://127.0.0.1:8000";
const REQUEST_TIMEOUT_MS = 8000;
const DIAGNOSTIC_TIMEOUT_MS = 3500;

interface BackendErrorShape {
  code?: unknown;
  message?: unknown;
  request_id?: unknown;
}

const KNOWN_ERROR_MESSAGES: Record<string, string> = {
  UNAUTHORIZED: "Authentication with the MerchantOp backend failed.",
  FORBIDDEN: "Access to this backend operation was denied.",
  NOT_FOUND: "The requested merchant resource was not found.",
  VALIDATION_ERROR: "Invalid request parameters were rejected.",
  RATE_LIMIT_EXCEEDED: "Rate limit exceeded. Please retry shortly.",
  UPSTREAM_RATE_LIMIT: "WooCommerce rate limit reached. Please retry shortly.",
  UPSTREAM_AUTH_FAILED: "WooCommerce rejected the configured API credentials.",
  UPSTREAM_ACCESS_DENIED: "WooCommerce denied access to the store endpoint.",
  CONFIGURATION_ERROR: "MerchantOp store configuration is incomplete or invalid.",
  UPSTREAM_TIMEOUT: "The WooCommerce store request timed out.",
  UPSTREAM_UNAVAILABLE: "Unable to connect to the WooCommerce store.",
  INVALID_UPSTREAM_RESPONSE: "WooCommerce returned an unexpected response format.",
  INTERNAL_ERROR: "An unexpected internal backend error occurred.",
};

function getBackendUrl(): string {
  const raw = process.env.BACKEND_URL?.trim() || DEFAULT_BACKEND_URL;
  return raw.replace(/\/+$/, "");
}

function getInternalApiKey(): string {
  return process.env.MERCHANTOP_INTERNAL_API_KEY?.trim() || "";
}

function sanitizeSafeReason(rawReason: unknown): string | null {
  if (typeof rawReason !== "string") return null;
  const cleaned = rawReason.replace(/[\r\n\t]+/g, " ").trim();
  if (!cleaned) return null;
  const lower = cleaned.toLowerCase();
  if (
    lower.includes("ck_") ||
    lower.includes("cs_") ||
    lower.includes("authorization") ||
    lower.includes("password") ||
    lower.includes("secret=")
  ) {
    return null;
  }
  return cleaned.slice(0, 160);
}

function mapErrorStatusFallback(status: number): { code: string; message: string } {
  if (status === 401) return { code: "UNAUTHORIZED", message: KNOWN_ERROR_MESSAGES.UNAUTHORIZED };
  if (status === 403) return { code: "FORBIDDEN", message: KNOWN_ERROR_MESSAGES.FORBIDDEN };
  if (status === 404) return { code: "NOT_FOUND", message: KNOWN_ERROR_MESSAGES.NOT_FOUND };
  if (status === 422) return { code: "VALIDATION_ERROR", message: KNOWN_ERROR_MESSAGES.VALIDATION_ERROR };
  if (status === 429) return { code: "RATE_LIMIT_EXCEEDED", message: KNOWN_ERROR_MESSAGES.RATE_LIMIT_EXCEEDED };
  if (status === 503) return { code: "CONFIGURATION_ERROR", message: KNOWN_ERROR_MESSAGES.CONFIGURATION_ERROR };
  if (status === 504) return { code: "UPSTREAM_TIMEOUT", message: KNOWN_ERROR_MESSAGES.UPSTREAM_TIMEOUT };
  if (status === 502) return { code: "UPSTREAM_UNAVAILABLE", message: KNOWN_ERROR_MESSAGES.UPSTREAM_UNAVAILABLE };
  return { code: "INTERNAL_ERROR", message: KNOWN_ERROR_MESSAGES.INTERNAL_ERROR };
}

async function parseSafeErrorPayload(
  res: Response
): Promise<{ error: string; code: string; requestId?: string }> {
  const fallback = mapErrorStatusFallback(res.status);
  const headerRequestId = res.headers.get("X-Request-ID")?.trim() || undefined;

  let body: BackendErrorShape | null = null;
  try {
    const parsed = (await res.json()) as unknown;
    if (parsed && typeof parsed === "object") {
      body = parsed as BackendErrorShape;
    }
  } catch {
    body = null;
  }

  const rawCode = typeof body?.code === "string" ? body.code.trim() : "";
  const code = rawCode in KNOWN_ERROR_MESSAGES ? rawCode : fallback.code;
  const bodyRequestId =
    typeof body?.request_id === "string" && body.request_id.trim()
      ? body.request_id.trim()
      : undefined;

  const requestId = bodyRequestId || headerRequestId;

  let message = KNOWN_ERROR_MESSAGES[code] ?? fallback.message;
  if (code === "CONFIGURATION_ERROR") {
    const safeCfg = sanitizeSafeReason(body?.message);
    if (safeCfg) {
      message = safeCfg;
    }
  }

  return { error: message, code, requestId };
}

export async function fetchFromBackend<T>(
  endpoint: string,
  options?: { timeoutMs?: number }
): Promise<ApiResult<T>> {
  const session = await getCurrentSession();
  if (!session) {
    return {
      error: "Authentication required.",
      code: "UNAUTHORIZED",
      status: 401,
    };
  }

  const url = `${getBackendUrl()}${endpoint}`;
  const internalKey = getInternalApiKey();
  const headers: HeadersInit = internalKey
    ? { "X-Internal-API-Key": internalKey }
    : {};

  try {
    const res = await fetch(url, {
      headers,
      cache: "no-store",
      signal: AbortSignal.timeout(options?.timeoutMs ?? REQUEST_TIMEOUT_MS),
    });
    if (!res.ok) {
      const safeErr = await parseSafeErrorPayload(res);
      return {
        error: safeErr.error,
        code: safeErr.code,
        requestId: safeErr.requestId,
        status: res.status,
      };
    }

    const data = (await res.json()) as T;
    const requestId = res.headers.get("X-Request-ID")?.trim() || undefined;
    return { data, requestId, status: 200 };
  } catch (err: unknown) {
    const isTimeout =
      err instanceof DOMException
        ? err.name === "TimeoutError" || err.name === "AbortError"
        : err instanceof Error && err.name === "AbortError";
    if (isTimeout) {
      return {
        error: KNOWN_ERROR_MESSAGES.UPSTREAM_TIMEOUT,
        code: "UPSTREAM_TIMEOUT",
        status: 504,
      };
    }
    return {
      error: "Backend service unavailable or unreachable.",
      code: "UPSTREAM_UNAVAILABLE",
      status: 502,
    };
  }
}

export async function getOrders(
  page = 1,
  perPage = 10
): Promise<ApiResult<PaginatedResponse<OrderSummary>>> {
  const safePage = Number.isSafeInteger(page) && page >= 1 ? page : 1;
  const safePerPage =
    Number.isSafeInteger(perPage) && perPage >= 1 && perPage <= 50 ? perPage : 10;
  const params = new URLSearchParams({
    page: String(safePage),
    per_page: String(safePerPage),
  });
  return fetchFromBackend<PaginatedResponse<OrderSummary>>(
    `/api/orders?${params.toString()}`
  );
}

export async function getOrder(id: string): Promise<ApiResult<Order>> {
  const parsedId = parsePositiveIntId(id);
  if (parsedId === null) {
    return {
      error: "Invalid order ID. Provide a positive integer.",
      code: "VALIDATION_ERROR",
      status: 400,
    };
  }
  return fetchFromBackend<Order>(`/api/orders/${parsedId}`);
}

export async function searchProducts(
  query: string,
  page = 1,
  perPage = 10
): Promise<ApiResult<PaginatedResponse<ProductSummary>>> {
  const safePage = Number.isSafeInteger(page) && page >= 1 ? page : 1;
  const safePerPage =
    Number.isSafeInteger(perPage) && perPage >= 1 && perPage <= 50 ? perPage : 10;
  const params = new URLSearchParams({
    page: String(safePage),
    per_page: String(safePerPage),
  });
  const trimmedQuery = query.trim();
  if (trimmedQuery) {
    params.set("query", trimmedQuery.slice(0, 100));
  }
  return fetchFromBackend<PaginatedResponse<ProductSummary>>(
    `/api/products?${params.toString()}`
  );
}

export async function getProduct(id: string): Promise<ApiResult<Product>> {
  const parsedId = parsePositiveIntId(id);
  if (parsedId === null) {
    return {
      error: "Invalid product ID. Provide a positive integer.",
      code: "VALIDATION_ERROR",
      status: 400,
    };
  }
  return fetchFromBackend<Product>(`/api/products/${parsedId}`);
}

export async function getLowStock(
  threshold: number
): Promise<ApiResult<LowStockResponse<ProductSummary>>> {
  const safeThreshold = clampThreshold(threshold);
  const params = new URLSearchParams({ threshold: String(safeThreshold) });
  return fetchFromBackend<LowStockResponse<ProductSummary>>(
    `/api/products/low-stock?${params.toString()}`
  );
}

export async function getHealth(): Promise<ApiResult<{ status: string }>> {
  return fetchFromBackend<{ status: string }>("/health", {
    timeoutMs: DIAGNOSTIC_TIMEOUT_MS,
  });
}

export async function getReadiness(): Promise<
  ApiResult<{ status: string; reason: string | null }>
> {
  return fetchFromBackend<{ status: string; reason: string | null }>("/ready", {
    timeoutMs: DIAGNOSTIC_TIMEOUT_MS,
  });
}

async function probeLiveness(checkedAt: string): Promise<DiagnosticCheck> {
  const res = await fetchFromBackend<{ status: string }>("/health", {
    timeoutMs: DIAGNOSTIC_TIMEOUT_MS,
  });
  if (res.status === 200 && res.data?.status === "ok") {
    return {
      label: "Backend Liveness (/health)",
      state: "reachable",
      summary: "Backend API process is reachable and responding.",
      checkedAt,
      requestId: res.requestId,
    };
  }
  return {
    label: "Backend Liveness (/health)",
    state: "unavailable",
    summary: res.error || "Backend API is unreachable.",
    checkedAt,
    requestId: res.requestId,
  };
}

async function probeReadiness(checkedAt: string): Promise<DiagnosticCheck> {
  const url = `${getBackendUrl()}/ready`;
  try {
    const res = await fetch(url, {
      cache: "no-store",
      signal: AbortSignal.timeout(DIAGNOSTIC_TIMEOUT_MS),
    });
    const requestId = res.headers.get("X-Request-ID")?.trim() || undefined;
    const body = (await res.json().catch(() => null)) as {
      status?: unknown;
      reason?: unknown;
    } | null;

    if (res.status === 200 && body?.status === "ready") {
      return {
        label: "Backend Readiness (/ready)",
        state: "ready",
        summary:
          "Server configuration validation passed (local config check only; does not verify live WooCommerce store reachability).",
        checkedAt,
        requestId,
      };
    }

    if (res.status === 503) {
      const reason =
        sanitizeSafeReason(body?.reason) ||
        "Backend configuration is incomplete.";
      return {
        label: "Backend Readiness (/ready)",
        state: "not_ready",
        summary: reason,
        checkedAt,
        requestId,
      };
    }

    return {
      label: "Backend Readiness (/ready)",
      state: "unavailable",
      summary: "Readiness endpoint returned an unexpected status.",
      checkedAt,
      requestId,
    };
  } catch {
    return {
      label: "Backend Readiness (/ready)",
      state: "unavailable",
      summary: "Backend readiness endpoint is unreachable.",
      checkedAt,
    };
  }
}

async function probeWooCommerce(checkedAt: string): Promise<DiagnosticCheck> {
  const res = await fetchFromBackend<PaginatedResponse<OrderSummary>>(
    "/api/orders?page=1&per_page=1",
    { timeoutMs: DIAGNOSTIC_TIMEOUT_MS }
  );

  if (res.status === 200) {
    return {
      label: "WooCommerce Store Connectivity",
      state: "connected",
      summary: "Verified read-only WooCommerce REST API connectivity.",
      checkedAt,
      requestId: res.requestId,
    };
  }

  if (res.code === "CONFIGURATION_ERROR" || res.status === 503) {
    return {
      label: "WooCommerce Store Connectivity",
      state: "misconfigured",
      summary: res.error || "WooCommerce connector configuration is incomplete.",
      checkedAt,
      requestId: res.requestId,
    };
  }

  if (res.status === 401 || res.code === "UNAUTHORIZED") {
    return {
      label: "WooCommerce Store Connectivity",
      state: "backend_auth_failed",
      summary:
        "Cannot probe WooCommerce: MerchantOp frontend-to-backend internal authentication failed (HTTP 401). Verify MERCHANTOP_INTERNAL_API_KEY.",
      checkedAt,
      requestId: res.requestId,
    };
  }

  if (
    res.code === "UPSTREAM_AUTH_FAILED" ||
    res.code === "UPSTREAM_ACCESS_DENIED"
  ) {
    return {
      label: "WooCommerce Store Connectivity",
      state: "auth_failed",
      summary:
        res.error || "WooCommerce rejected the configured API credentials.",
      checkedAt,
      requestId: res.requestId,
    };
  }

  if (res.code === "UPSTREAM_TIMEOUT" || res.status === 504) {
    return {
      label: "WooCommerce Store Connectivity",
      state: "timeout",
      summary: res.error || "WooCommerce connectivity probe timed out.",
      checkedAt,
      requestId: res.requestId,
    };
  }

  if (res.code === "UPSTREAM_RATE_LIMIT" || res.code === "RATE_LIMIT_EXCEEDED") {
    return {
      label: "WooCommerce Store Connectivity",
      state: "rate_limited",
      summary: res.error || "Rate limit reached during connectivity probe.",
      checkedAt,
      requestId: res.requestId,
    };
  }

  return {
    label: "WooCommerce Store Connectivity",
    state: "unavailable",
    summary: res.error || "Unable to connect to WooCommerce through backend.",
    checkedAt,
    requestId: res.requestId,
  };
}

async function probeMcpEndpoint(checkedAt: string): Promise<DiagnosticCheck> {
  const url = `${getBackendUrl()}/mcp`;
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
      cache: "no-store",
      signal: AbortSignal.timeout(DIAGNOSTIC_TIMEOUT_MS),
    });
    const requestId = res.headers.get("X-Request-ID")?.trim() || undefined;

    if (res.status === 401) {
      return {
        label: "MCP Streamable HTTP (/mcp)",
        state: "auth_required",
        summary:
          "Endpoint /mcp is reachable and requires Bearer authentication (token configuration status is unknown to the frontend).",
        checkedAt,
        requestId,
      };
    }

    if (res.status === 429) {
      return {
        label: "MCP Streamable HTTP (/mcp)",
        state: "rate_limited",
        summary: "Endpoint /mcp is reachable (currently rate-limited).",
        checkedAt,
        requestId,
      };
    }

    if (res.status === 404 || res.status >= 500) {
      return {
        label: "MCP Streamable HTTP (/mcp)",
        state: "unavailable",
        summary: "Endpoint /mcp is unavailable.",
        checkedAt,
        requestId,
      };
    }

    return {
      label: "MCP Streamable HTTP (/mcp)",
      state: "reachable",
      summary: "Endpoint /mcp is reachable.",
      checkedAt,
      requestId,
    };
  } catch {
    return {
      label: "MCP Streamable HTTP (/mcp)",
      state: "unavailable",
      summary: "Endpoint /mcp is unreachable.",
      checkedAt,
    };
  }
}

export async function getDiagnostics(): Promise<ApiResult<DiagnosticsReport>> {
  const session = await getCurrentSession();
  if (!session) {
    return {
      error: "Authentication required.",
      code: "UNAUTHORIZED",
      status: 401,
    };
  }

  const checkedAt = new Date().toISOString();
  const [liveness, readiness, woocommerce, mcp] = await Promise.all([
    probeLiveness(checkedAt),
    probeReadiness(checkedAt),
    probeWooCommerce(checkedAt),
    probeMcpEndpoint(checkedAt),
  ]);

  return {
    status: 200,
    data: { liveness, readiness, woocommerce, mcp },
  };
}
