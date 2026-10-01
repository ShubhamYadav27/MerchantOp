export default function McpToolsPage() {
  const tools = [
    {
      name: "list_orders",
      purpose: "List WooCommerce orders with pagination, optional status, and search.",
      input: "page (int), per_page (int, max 50), status (str), search (str)",
      canDo: "Retrieve a paginated list of basic order summaries including IDs, totals, and item counts.",
      cannotDo: "Cannot return full PII like customer addresses, emails, or phone numbers. Cannot return more than 50 orders per page."
    },
    {
      name: "get_order",
      purpose: "Get detailed information for a specific order by ID.",
      input: "order_id (int)",
      canDo: "Retrieve line items, shipping totals, and basic normalized order context.",
      cannotDo: "Cannot retrieve un-normalized raw WooCommerce payload. Cannot retrieve customer PII."
    },
    {
      name: "search_products",
      purpose: "Search and list WooCommerce products with pagination.",
      input: "query (str), page (int), per_page (int, max 50)",
      canDo: "Search products by keyword and retrieve stock status, price, and basic details.",
      cannotDo: "Cannot modify product availability. Cannot exceed 50 products per page."
    },
    {
      name: "get_product",
      purpose: "Get detailed information for a specific product by ID.",
      input: "product_id (int)",
      canDo: "Retrieve detailed description, price points, and stock quantity.",
      cannotDo: "Cannot retrieve raw WooCommerce payload."
    },
    {
      name: "low_stock_products",
      purpose: "Identify products whose stock quantity is strictly below a given threshold.",
      input: "threshold (int, min 1, max 100)",
      canDo: "Surface inventory intelligence and explicitly low-stock items.",
      cannotDo: "Cannot update inventory levels. Cannot query thresholds above 100."
    }
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold leading-tight text-gray-900">MCP Tool Registry</h1>
        <p className="mt-2 text-sm text-gray-600">The 5 approved Model Context Protocol tools exposed to the Agent Studio.</p>
      </div>

      <div className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden">
        <ul role="list" className="divide-y divide-gray-200">
          {tools.map((tool) => (
            <li key={tool.name} className="p-6">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-lg font-medium text-indigo-600 font-mono">{tool.name}</h3>
                <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-green-100 text-green-800">
                  Read-Only
                </span>
              </div>
              <div className="space-y-3 text-sm text-gray-700">
                <div>
                  <span className="font-semibold">Purpose:</span> {tool.purpose}
                </div>
                <div>
                  <span className="font-semibold">Input Summary:</span> <code className="bg-gray-100 px-1 py-0.5 rounded text-xs text-gray-800">{tool.input}</code>
                </div>
                <div className="bg-green-50 p-3 rounded-md border border-green-100">
                  <span className="font-semibold text-green-800">✓ What it can do:</span> 
                  <p className="text-green-700 mt-1">{tool.canDo}</p>
                </div>
                <div className="bg-red-50 p-3 rounded-md border border-red-100">
                  <span className="font-semibold text-red-800">✗ What it cannot do:</span> 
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
