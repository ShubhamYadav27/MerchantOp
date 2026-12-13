# ADR-007: Low-Stock Scanning Semantics

## 1. Status
Accepted (Implemented in Phase 2B: `backend/app/models/pagination.py`, `backend/app/services/products.py`, `backend/app/api/router.py`, `backend/app/mcp/tools.py`; Phase 4 UI truncation banner pending)

## 2. Context
Phase 0 found two problems in `ProductService.find_low_stock_products` ([products.py](file:///c:/MerchantOp/backend/app/services/products.py#L61-L91)) and its docs:
1. It fetches only page 1 (`per_page=50`) of `/wp-json/wc/v3/products`, silently missing low-stock items on pages 2+ in any catalog larger than 50 products.
2. Code compares `qty <= threshold` ("at or below") with `0 <= threshold <= 10000` in MCP and unbounded in REST, while docs/UI inconsistently state `"strictly below"` and `min 1, max 100`.
3. WooCommerce REST API v3 `/products` supports `per_page` (up to 100 in WC, capped at 50 in MerchantOp) and `X-WP-Total` / `X-WP-TotalPages`, but has no native `stock_quantity <= N` query filter.

## 3. Problem
How should `low_stock_products` (shared by MCP `low_stock_products` and `GET /api/products/low-stock`) scan products accurately across multi-page catalogs without causing unbounded upstream API calls, timeouts, or rate-limit exhaustion?

## 4. Options Considered

### Option A: Single-Page Scan Only (Max 50 Products)
- **Rejected:** Misses low-stock items for almost every realistic merchant store (>50 products).

### Option B: Unbounded Full-Catalog Exhaustive Scan
- **Rejected:** A 10,000-SKU store would trigger 200 sequential WooCommerce calls per request, causing timeouts and upstream 429 lockouts.

### Option C: Bounded Multi-Page Scan (Max 5 Pages / 250 Products) with Explicit Truncation Metadata
- Fetch sequentially from page `1` up to `MAX_LOW_STOCK_PAGES = 5` with `per_page = 50` (maximum `250` products scanned per invocation), stopping early when all pages are consumed, and reporting `scanned_items`, `scanned_pages`, and `truncated` explicitly.

## 5. Decision
Adopt **Option C** (Phase 1B Decision C):

1. **Threshold Semantics:**
   - Parameter `threshold: StrictInt`, bounded **`0 <= threshold <= 100`**, default **`5`** (identical across MCP and `GET /api/products/low-stock`).
   - Comparison is **inclusive (`qty <= threshold`)**: e.g. `threshold=0` finds managed items at `0` (or negative backorder quantities if numeric); `threshold=5` finds `stock_quantity <= 5`.
2. **Product Eligibility Rules:**
   - **Included:** `manage_stock is True`, `stock_quantity is not None`, `stock_quantity` is a finite numeric value (`int`, finite `float`, or valid finite numeric string, excluding booleans and non-finite values), and `stock_quantity <= threshold`.
   - **Excluded:** `manage_stock` is `False` or missing; `stock_quantity is None`; booleans (`True`, `False`), non-finite values (`NaN`, `inf`, `-inf`, `"NaN"`, `"Infinity"`), and empty/non-numeric strings (e.g. `""`, `"lots"`, `"abc"`).
   - **Variable Products:** WooCommerce parent `variable` products typically have `manage_stock=False` (unless stock is managed at parent level) while stock lives on `/products/{id}/variations`. Stage A evaluates top-level `/products` records only (`manage_stock=True`) and explicitly documents in `mcp-contract.md` and UI tooltips that per-variation stock under `manage_stock=False` parent products is not expanded in Stage A.
3. **Bounded Multi-Page Scanning & Termination:**
   - `MAX_PAGES = 5`, `PER_PAGE = 50` -> maximum **250 scanned products** per call.
   - Start at `page = 1`. After each `list_products(page=p, per_page=50)` call:
     - Stop if response list is empty (`len == 0`).
     - Stop if `X-WP-TotalPages` is present and `p >= total_pages`.
     - Stop if `len(raw_products) < 50` (only when `total_pages` header is absent—indicates final page).
     - Stop if `p == MAX_PAGES` (`5`).
4. **Truncation / Partial-Result Communication (`LowStockResponse`):**
   - Return **only matching low-stock `ProductSummary` items** (never non-matching items).
   - Include explicit scan metadata:
     - `total_items: int | None` (catalog total from `X-WP-Total` if provided)
     - `total_pages: int | None` (catalog total pages from `X-WP-TotalPages` if provided)
     - `scanned_items: int` (total products inspected, `<= 250`)
     - `scanned_pages: int` (upstream pages fetched, `1..5`)
     - `truncated: bool` (`True` if `total_pages > 5`, or if `total_pages` is absent and page `5` returned a full `50` items suggesting additional pages may exist; `False` otherwise).
5. **Failure Handling During Multi-Page Scan:**
   - If page `1` fails, raise the typed `WooCommerceError` immediately (`502`/`503`/`504`/`429` or MCP `ToolError`).
   - If page `k > 1` fails after retries (`ADR-006`), **fail fast and raise the typed `WooCommerceError`** rather than silently returning incomplete partial matches as if the scan succeeded—avoiding false reassurance that the catalog has no other low-stock items.

## 6. Rationale
- Covers up to 250 products cleanly within a single fast request budget (at most 5 sequential `GET` requests).
- Explicit `truncated: true` prevents AI agents and operators from assuming a 1,000-product catalog was exhaustively scanned.
- Failing fast on mid-scan upstream error prevents silent false-negative inventory blind spots.

## 7. Trade-offs
- Stores with >250 products receive results from the first 250 catalog products only (`truncated=True`). Exhaustive async background jobs/webhooks are deferred beyond Stage A.
- Variable products managing stock solely at variation level are excluded unless parent `manage_stock=True`.

## 8. Security Implications
- Hard upper cap of 5 upstream pages (`<= 250` items) and `threshold <= 100` prevents amplification/DoS against WooCommerce from a single MCP/UI call.

## 9. Consequences
- `ProductService.find_low_stock_products` implements the 5-page loop and returns `LowStockResponse`.
- Frontend `/products/low-stock` displays a clear banner when `truncated === true` (showing `scanned_items` / `total_items` scanned) and aligns input bounds to `min=0, max=100` with `"at or below"` wording.

## 10. Acceptance Criteria
1. 120-product mocked catalog (3 pages) returns matching low-stock items across all 3 pages with `scanned_pages=3`, `scanned_items=120`, `truncated=false`.
2. 300-product mocked catalog (`X-WP-TotalPages: 6`) stops after 5 pages (`scanned_pages=5`, `scanned_items=250`, `truncated=true`).
3. Unmanaged (`manage_stock=False`), null (`stock_quantity=None`), boolean (`True`/`False`), non-finite (`NaN`, `inf`, `-inf`, `"NaN"`, `"Infinity"`), and empty/non-numeric stock values are excluded; finite `int`, finite `float`, and finite numeric strings (including `stock_quantity == threshold` and `threshold=0`) are included.
4. Mid-scan failure on page 2 raises typed error (never silent partial data).
5. Variable product exclusion is documented in `mcp-contract.md` and UI copy.
