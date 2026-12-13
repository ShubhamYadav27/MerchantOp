import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import DiagnosticsPanel from "@/components/DiagnosticsPanel";
import ErrorBanner from "@/components/ErrorBanner";
import LoadingSkeleton from "@/components/LoadingSkeleton";
import LoginForm from "@/components/LoginForm";
import Navbar from "@/components/Navbar";
import OrderDetail from "@/app/orders/[id]/page";
import LowStockPage from "@/app/products/low-stock/page";
import ProductDetail from "@/app/products/[id]/page";
import * as api from "@/lib/api";
import * as auth from "@/lib/auth";
import {
  formatNullableDate,
  parsePageParam,
  parsePositiveIntId,
  parseThresholdParam,
} from "@/lib/validation";

const mockPush = vi.fn();
const mockRefresh = vi.fn();

vi.mock("next/navigation", () => ({
  usePathname: () => "/orders",
  useRouter: () => ({ push: mockPush, refresh: mockRefresh }),
  redirect: vi.fn(),
}));

describe("FE-02, FE-03, FE-04 & ONB-01 Validation, XSS Protection, & UI Rendering", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    mockPush.mockReset();
    mockRefresh.mockReset();
  });

  it("validates IDs, pagination bounds, thresholds, and nullable dates safely", () => {
    expect(parsePositiveIntId("42")).toBe(42);
    expect(parsePositiveIntId("0")).toBeNull();
    expect(parsePositiveIntId("-3")).toBeNull();
    expect(parsePositiveIntId("1.5")).toBeNull();
    expect(parsePositiveIntId("abc")).toBeNull();

    expect(parsePageParam("3")).toBe(3);
    expect(parsePageParam("0")).toBe(1);
    expect(parsePageParam("-2")).toBe(1);
    expect(parsePageParam("1abc")).toBe(1);
    expect(parsePageParam("NaN")).toBe(1);

    expect(parseThresholdParam("0")).toBe(0);
    expect(parseThresholdParam("100")).toBe(100);
    expect(parseThresholdParam("-5")).toBe(0);
    expect(parseThresholdParam("250")).toBe(100);
    expect(parseThresholdParam("bad")).toBe(5);
    expect(parseThresholdParam(undefined)).toBe(5);

    expect(formatNullableDate(null)).toBe("—");
    expect(formatNullableDate("not-a-date")).toBe("—");
  });

  it("renders ProductDetail safely without dangerouslySetInnerHTML or XSS execution", async () => {
    vi.spyOn(auth, "requirePageSession").mockResolvedValue({
      v: 1,
      iat: 1,
      exp: 9999999999,
      sid: "test-session-id-1234",
    });
    vi.spyOn(api, "getProduct").mockResolvedValue({
      status: 200,
      data: {
        id: 77,
        name: '<script>alert("xss")</script><img src=x onerror=alert(1)>Tea',
        sku: "TEA-77",
        price: "15.00",
        regular_price: "18.00",
        sale_price: "15.00",
        manage_stock: true,
        stock_status: "instock",
        stock_quantity: 2.5,
        status: "publish",
        date_created: null,
        date_modified: null,
      },
    });

    const element = await ProductDetail({
      params: Promise.resolve({ id: "77" }),
    });
    const { container } = render(element);

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(
      screen.getByRole("heading", {
        name: '<script>alert("xss")</script><img src=x onerror=alert(1)>Tea',
      })
    ).toBeInTheDocument();
    expect(screen.getByText("2.5")).toBeInTheDocument();
  });

  it("renders OrderDetail cleanly without shipping_total or item.id", async () => {
    vi.spyOn(auth, "requirePageSession").mockResolvedValue({
      v: 1,
      iat: 1,
      exp: 9999999999,
      sid: "test-session-id-1234",
    });
    vi.spyOn(api, "getOrder").mockResolvedValue({
      status: 200,
      data: {
        id: 101,
        status: "completed",
        currency: "USD",
        total: "45.00",
        date_created: null,
        date_modified: null,
        payment_method: "card",
        payment_method_title: "Credit Card",
        customer_id: 9,
        line_items: [
          { product_id: 12, name: "Ceramic Mug", quantity: 2, total: "45.00" },
        ],
        line_items_count: 2,
      },
    });

    const element = await OrderDetail({
      params: Promise.resolve({ id: "101" }),
    });
    render(element);

    expect(screen.getByText("Order #101")).toBeInTheDocument();
    expect(screen.getByText("Ceramic Mug")).toBeInTheDocument();
    expect(screen.queryByText(/Shipping Total/i)).toBeNull();
  });

  it("renders sanitized ErrorBanner with request_id", () => {
    render(
      <ErrorBanner
        title="Error loading orders"
        message="Unable to connect to the WooCommerce store."
        code="UPSTREAM_UNAVAILABLE"
        requestId="req-9988"
      />
    );
    expect(
      screen.getByText(/Unable to connect to the WooCommerce store/i)
    ).toBeInTheDocument();
    expect(screen.getByText(/Request ID: req-9988/)).toBeInTheDocument();
  });

  it("renders authenticated Navbar, toggles mobile drawer, triggers logout POST, and renders LoadingSkeleton", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), { status: 200 })
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<Navbar isAuthenticated={true} />);

    expect(screen.getByLabelText("Primary navigation")).toBeInTheDocument();
    const signOutBtn = screen.getByRole("button", { name: "Sign out" });

    const toggle = screen.getByRole("button", {
      name: /toggle navigation menu/i,
    });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByLabelText("Mobile navigation")).toBeInTheDocument();

    fireEvent.click(signOutBtn);
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith("/api/auth/logout", {
        method: "POST",
        credentials: "same-origin",
      });
      expect(mockPush).toHaveBeenCalledWith("/login");
      expect(mockRefresh).toHaveBeenCalled();
    });

    render(<LoadingSkeleton cards={2} rows={3} />);
    expect(screen.getByRole("status", { name: /loading content/i })).toBeInTheDocument();
  });

  it("handles LoginForm validation, pending/disabled state, invalid credentials error, and successful login", async () => {
    let resolveLogin: ((value: Response) => void) | undefined;
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(
        () =>
          new Promise<Response>((resolve) => {
            resolveLogin = resolve;
          })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ok: true }), { status: 200 })
      );
    vi.stubGlobal("fetch", fetchMock);

    const { container } = render(<LoginForm />);
    const input = screen.getByLabelText("Operator Password") as HTMLInputElement;
    const button = screen.getByRole("button", { name: "Sign in" });
    expect(input).toBeRequired();

    // 1. Submit invalid credentials -> pending button disables duplicate submit, then shows alert
    fireEvent.change(input, { target: { value: "wrong-password" } });
    fireEvent.submit(container.querySelector("form")!);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Signing in..." })).toBeDisabled();
    });

    resolveLogin?.(
      new Response(JSON.stringify({ error: "Invalid credentials." }), { status: 401 })
    );

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Invalid credentials.");
      expect(input.value).toBe("");
      expect(button).toHaveTextContent("Sign in");
      expect(button).not.toBeDisabled();
    });

    // 2. Submit valid password -> navigates to dashboard
    fireEvent.change(input, { target: { value: "valid-password" } });
    fireEvent.submit(container.querySelector("form")!);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenLastCalledWith("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ password: "valid-password" }),
      });
      expect(mockPush).toHaveBeenCalledWith("/");
      expect(mockRefresh).toHaveBeenCalled();
    });
  });

  it("renders DiagnosticsPanel badges for healthy, auth_required, backend_auth_failed, unavailable, and unknown states without secrets", () => {
    render(
      <DiagnosticsPanel
        report={{
          liveness: {
            label: "Backend Liveness (/health)",
            state: "reachable",
            summary: "Backend API process is reachable and responding.",
            checkedAt: "2026-12-13T10:00:00Z",
          },
          readiness: {
            label: "Backend Readiness (/ready)",
            state: "unknown",
            summary: "Status not verified yet.",
            checkedAt: "2026-12-13T10:00:00Z",
          },
          woocommerce: {
            label: "WooCommerce Store Connectivity",
            state: "backend_auth_failed",
            summary:
              "Cannot probe WooCommerce: MerchantOp frontend-to-backend internal authentication failed (HTTP 401). Verify MERCHANTOP_INTERNAL_API_KEY.",
            checkedAt: "2026-12-13T10:00:00Z",
            requestId: "req-401",
          },
          mcp: {
            label: "MCP Streamable HTTP (/mcp)",
            state: "auth_required",
            summary:
              "Endpoint /mcp is reachable and requires Bearer authentication (token configuration status is unknown to the frontend).",
            checkedAt: "2026-12-13T10:00:00Z",
            requestId: "req-mcp-401",
          },
        }}
      />
    );

    expect(screen.getByText("Reachable")).toBeInTheDocument();
    expect(screen.getByText("Status Unknown")).toBeInTheDocument();
    expect(screen.getByText("Backend Auth Failed")).toBeInTheDocument();
    expect(screen.getByText("Authentication Required")).toBeInTheDocument();
    expect(screen.getByText(/Request ID: req-401/)).toBeInTheDocument();
    expect(screen.getByText(/Request ID: req-mcp-401/)).toBeInTheDocument();

    render(
      <DiagnosticsPanel
        report={{
          liveness: {
            label: "Backend Liveness (/health)",
            state: "unavailable",
            summary: "Backend API is unreachable.",
            checkedAt: "2026-12-13T10:00:00Z",
          },
          readiness: {
            label: "Backend Readiness (/ready)",
            state: "ready",
            summary: "Local configuration check passed.",
            checkedAt: "2026-12-13T10:00:00Z",
          },
          woocommerce: {
            label: "WooCommerce Store Connectivity",
            state: "connected",
            summary: "Verified read-only WooCommerce REST API connectivity.",
            checkedAt: "2026-12-13T10:00:00Z",
          },
          mcp: {
            label: "MCP Streamable HTTP (/mcp)",
            state: "unavailable",
            summary: "Endpoint /mcp is unreachable.",
            checkedAt: "2026-12-13T10:00:00Z",
          },
        }}
      />
    );

    expect(screen.getAllByText("Unavailable")).toHaveLength(2);
    expect(screen.getByText("Ready")).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
  });

  it("renders LowStockPage data, truncation notice, empty state, and error state", async () => {
    vi.spyOn(auth, "requirePageSession").mockResolvedValue({
      v: 1,
      iat: 1,
      exp: 9999999999,
      sid: "test-session-id-1234",
    });

    // 1. Populated + truncated scan notice
    vi.spyOn(api, "getLowStock").mockResolvedValueOnce({
      status: 200,
      data: {
        items: [
          {
            id: 501,
            name: "Espresso Cup",
            sku: "CUP-501",
            price: "12.00",
            stock_status: "instock",
            stock_quantity: 2.5,
            status: "publish",
          },
        ],
        page: 1,
        per_page: 50,
        total_items: 310,
        total_pages: 7,
        scanned_items: 250,
        scanned_pages: 5,
        truncated: true,
      },
    });

    const populatedView = await LowStockPage({
      searchParams: Promise.resolve({ threshold: "5" }),
    });
    const { unmount: unmount1 } = render(populatedView);
    expect(screen.getByText("Espresso Cup")).toBeInTheDocument();
    expect(screen.getByText("2.5")).toBeInTheDocument();
    expect(
      screen.getByText(/Scan truncated at the 5-page \/ 250-item safety bound/i)
    ).toBeInTheDocument();
    unmount1();

    // 2. Empty state
    vi.spyOn(api, "getLowStock").mockResolvedValueOnce({
      status: 200,
      data: {
        items: [],
        page: 1,
        per_page: 50,
        total_items: 10,
        total_pages: 1,
        scanned_items: 10,
        scanned_pages: 1,
        truncated: false,
      },
    });
    const emptyView = await LowStockPage({
      searchParams: Promise.resolve({ threshold: "3" }),
    });
    const { unmount: unmount2 } = render(emptyView);
    expect(
      screen.getByText("No managed products found at or below threshold 3.")
    ).toBeInTheDocument();
    unmount2();

    // 3. Error state
    vi.spyOn(api, "getLowStock").mockResolvedValueOnce({
      status: 502,
      code: "UPSTREAM_UNAVAILABLE",
      requestId: "req-ls-502",
      error: "Unable to connect to the WooCommerce store.",
    });
    const errorView = await LowStockPage({
      searchParams: Promise.resolve({}),
    });
    render(errorView);
    expect(
      screen.getByText(/Error loading low stock products: Unable to connect to the WooCommerce store\./i)
    ).toBeInTheDocument();
    expect(screen.getByText(/Request ID: req-ls-502/)).toBeInTheDocument();
  });
});
