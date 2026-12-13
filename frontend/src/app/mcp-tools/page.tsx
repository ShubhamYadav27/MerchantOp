import { requirePageSession } from "@/lib/auth";

export default async function McpToolsPage() {
  await requirePageSession();

  const tools = [
    {
      name: "list_orders",
      purpose: "List normalized WooCommerce orders with pagination, optional status, and search.",
      input: "page (StrictInt >= 1), per_page (StrictInt 1..50), status (trimmed slug), search (non-empty trimmed str)",
      canDo: "Retrieve a paginated list of normalized order summaries including IDs, status, totals, and item counts.",
      cannotDo: "Cannot return customer PII (addresses, emails, phones). Cannot exceed 50 orders per page or mutate orders.",
    },
    {
      name: "get_order",
      purpose: "Get normalized details and line items for a specific order by ID.",
      input: "order_id (StrictInt > 0)",
      canDo: "Retrieve normalized order summary, payment method title, customer reference ID, and line items.",
      cannotDo: "Cannot retrieve un-normalized raw WooCommerce payload, shipping PII, or modify/refund orders.",
    },
    {
      name: "search_products",
      purpose: "Search or list WooCommerce products with optional text filter and pagination.",
      input: "search (optional non-empty trimmed str), page (StrictInt >= 1), per_page (StrictInt 1..50)",
      canDo: "Filter or browse catalog products and retrieve stock status, price, and finite stock quantities.",
      cannotDo: "Cannot modify product availability or exceed 50 products per page.",
    },
    {
      name: "get_product",
      purpose: "Get detailed normalized information for a specific product by ID.",
      input: "product_id (StrictInt > 0)",
      canDo: "Retrieve SKU, pricing, stock management flags, and finite numeric stock quantity.",
      cannotDo: "Cannot expose raw HTML descriptions, raw WooCommerce payloads, or update product records.",
    },
    {
      name: "low_stock_products",
      purpose: "Identify managed-stock products with finite numeric stock at or below (<=) a threshold.",
      input: "threshold (StrictInt 0..100, default 5)",
      canDo: "Scan up to 5 pages (250 top-level products) and return matching low-stock items with scan/truncation metadata.",
      cannotDo: "Cannot update inventory levels, expand unmanaged variation-only stock, or scan past the 250-item safety limit.",
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold leading-tight text-gray-900">
          MCP Tool Registry
        </h1>
        <p className="mt-2 text-sm text-gray-600">
          The 5 approved read-only Model Context Protocol tools exposed at
          canonical <code className="font-mono">/mcp</code> via Streamable HTTP.
        </p>
      </div>

      <div className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden">
        <ul role="list" className="divide-y divide-gray-200">
          {tools.map((tool) => (
            <li key={tool.name} className="p-6">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-lg font-medium text-indigo-600 font-mono">
                  {tool.name}
                </h2>
                <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-green-100 text-green-800">
                  Read-Only
                </span>
              </div>
              <div className="space-y-3 text-sm text-gray-700">
                <div>
                  <span className="font-semibold">Purpose:</span> {tool.purpose}
                </div>
                <div>
                  <span className="font-semibold">Input Summary:</span>{" "}
                  <code className="bg-gray-100 px-1.5 py-0.5 rounded text-xs text-gray-800">
                    {tool.input}
                  </code>
                </div>
                <div className="bg-green-50 p-3 rounded-md border border-green-100">
                  <span className="font-semibold text-green-800">
                    What it can do:
                  </span>
                  <p className="text-green-700 mt-1">{tool.canDo}</p>
                </div>
                <div className="bg-red-50 p-3 rounded-md border border-red-100">
                  <span className="font-semibold text-red-800">
                    What it cannot do:
                  </span>
                  <p className="text-red-700 mt-1">{tool.cannotDo}</p>
                </div>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
