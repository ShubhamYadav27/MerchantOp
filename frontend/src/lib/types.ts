export interface OrderLineItem {
  product_id: number;
  name: string;
  quantity: number;
  total: string;
}

export interface OrderSummary {
  id: number;
  status: string;
  currency: string;
  total: string;
  date_created: string | null;
  line_items_count: number;
}

export interface Order {
  id: number;
  status: string;
  currency: string;
  total: string;
  date_created: string | null;
  date_modified: string | null;
  payment_method: string | null;
  payment_method_title: string | null;
  customer_id: number;
  line_items: OrderLineItem[];
  line_items_count: number;
}

export interface ProductSummary {
  id: number;
  name: string;
  sku: string;
  price: string;
  stock_status: string;
  stock_quantity: number | null;
  status: string;
}

export interface Product {
  id: number;
  name: string;
  sku: string;
  price: string;
  regular_price: string;
  sale_price: string;
  manage_stock: boolean;
  stock_status: string;
  stock_quantity: number | null;
  status: string;
  date_created: string | null;
  date_modified: string | null;
}

export interface PaginatedResponse<T> {
  items: T[];
  page: number;
  per_page: number;
  total_items: number | null;
  total_pages: number | null;
}

export interface LowStockResponse<T> extends PaginatedResponse<T> {
  scanned_items: number;
  scanned_pages: number;
  truncated: boolean;
}

export interface ApiResult<T> {
  data?: T;
  error?: string;
  code?: string;
  requestId?: string;
  status: number;
}

export type DiagnosticState =
  | "reachable"
  | "ready"
  | "not_ready"
  | "connected"
  | "auth_required"
  | "auth_failed"
  | "backend_auth_failed"
  | "misconfigured"
  | "timeout"
  | "rate_limited"
  | "unavailable"
  | "unknown";

export interface DiagnosticCheck {
  label: string;
  state: DiagnosticState;
  summary: string;
  checkedAt: string;
  requestId?: string;
}

export interface DiagnosticsReport {
  liveness: DiagnosticCheck;
  readiness: DiagnosticCheck;
  woocommerce: DiagnosticCheck;
  mcp: DiagnosticCheck;
}
