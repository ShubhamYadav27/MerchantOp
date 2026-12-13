import Link from "next/link";
import { redirect } from "next/navigation";
import ErrorBanner from "@/components/ErrorBanner";
import { getLowStock } from "@/lib/api";
import { requirePageSession } from "@/lib/auth";
import type { ProductSummary } from "@/lib/types";
import {
  DEFAULT_LOW_STOCK_THRESHOLD,
  parseThresholdParam,
} from "@/lib/validation";

export default async function LowStockPage({
  searchParams,
}: {
  searchParams: Promise<{ threshold?: string }>;
}) {
  await requirePageSession();

  const resolvedSearchParams = await searchParams;
  const threshold = parseThresholdParam(
    resolvedSearchParams.threshold,
    DEFAULT_LOW_STOCK_THRESHOLD
  );
  const res = await getLowStock(threshold);

  async function handleFilter(formData: FormData) {
    "use server";
    await requirePageSession();
    const raw = formData.get("threshold");
    const parsed = parseThresholdParam(
      typeof raw === "string" ? raw : undefined,
      DEFAULT_LOW_STOCK_THRESHOLD
    );
    redirect(`/products/low-stock?threshold=${encodeURIComponent(String(parsed))}`);
  }

  const items = res.data?.items ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center space-y-4 sm:space-y-0">
        <div>
          <h1 className="text-3xl font-bold leading-tight text-gray-900">
            Low Stock Intelligence
          </h1>
          <p className="mt-2 text-sm text-gray-600">
            Read-only monitoring of managed-stock products at or below threshold{" "}
            <span className="font-medium">{threshold}</span>.
          </p>
        </div>
        <form action={handleFilter} className="flex items-center space-x-2">
          <label
            htmlFor="threshold"
            className="text-sm font-medium text-gray-700"
          >
            Threshold:
          </label>
          <input
            type="number"
            name="threshold"
            id="threshold"
            min={0}
            max={100}
            defaultValue={threshold}
            className="shadow-sm focus:ring-indigo-500 focus:border-indigo-500 block w-20 sm:text-sm border-gray-300 rounded-md px-3 py-2 border"
          />
          <button
            type="submit"
            className="inline-flex items-center px-4 py-2 border border-gray-300 text-sm font-medium rounded-md text-gray-700 bg-gray-50 hover:bg-gray-100"
          >
            Apply
          </button>
        </form>
      </div>

      <div className="rounded-md bg-blue-50 p-4 border border-blue-100">
        <p className="text-sm text-blue-700">
          This is a read-only inventory intelligence view matching items with
          managed finite numeric stock at or below ({`<=`}) the threshold (up
          to 5 pages / 250 top-level products per scan).
        </p>
      </div>

      {res.error ? (
        <ErrorBanner
          title="Error loading low stock products"
          message={res.error}
          code={res.code}
          requestId={res.requestId}
        />
      ) : (
        <div className="space-y-4">
          {res.data && (
            <div
              className={`rounded-md p-4 border ${
                res.data.truncated
                  ? "bg-yellow-50 border-yellow-200 text-yellow-800"
                  : "bg-gray-50 border-gray-200 text-gray-700"
              }`}
            >
              <p className="text-sm">
                Scanned{" "}
                <span className="font-semibold">{res.data.scanned_items}</span>{" "}
                products across{" "}
                <span className="font-semibold">{res.data.scanned_pages}</span>{" "}
                page(s)
                {res.data.total_items !== null
                  ? ` (catalog total: ${res.data.total_items})`
                  : ""}
                .
                {res.data.truncated
                  ? " Scan truncated at the 5-page / 250-item safety bound; additional catalog items beyond page 5 were not inspected."
                  : ""}
              </p>
            </div>
          )}

          <div className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden">
            {items.length === 0 ? (
              <div className="text-center py-12">
                <p className="text-sm text-gray-500">
                  No managed products found at or below threshold {threshold}.
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-gray-200">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Product
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        SKU
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Stock Quantity
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Threshold
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Status
                      </th>
                      <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Action
                      </th>
                    </tr>
                  </thead>
                  <tbody className="bg-white divide-y divide-gray-200">
                    {items.map((product: ProductSummary) => (
                      <tr key={product.id}>
                        <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">
                          {product.name}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {product.sku || "-"}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm font-bold text-red-600">
                          {product.stock_quantity ?? "—"}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          &le; {threshold}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {product.stock_status === "instock" ? (
                            <span className="text-yellow-700 font-medium">
                              Low Stock
                            </span>
                          ) : (
                            <span className="text-red-600 font-medium">
                              Out of Stock
                            </span>
                          )}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-right text-sm font-medium">
                          <Link
                            href={`/products/${product.id}`}
                            className="text-indigo-600 hover:text-indigo-900"
                          >
                            View
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
