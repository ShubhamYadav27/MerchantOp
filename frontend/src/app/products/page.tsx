import Link from "next/link";
import { redirect } from "next/navigation";
import ErrorBanner from "@/components/ErrorBanner";
import { searchProducts } from "@/lib/api";
import { requirePageSession } from "@/lib/auth";
import type { ProductSummary } from "@/lib/types";
import { parsePageParam } from "@/lib/validation";

function buildProductsHref(page: number, query: string): string {
  const params = new URLSearchParams({ page: String(page) });
  if (query) {
    params.set("query", query);
  }
  return `/products?${params.toString()}`;
}

export default async function ProductsPage({
  searchParams,
}: {
  searchParams: Promise<{ query?: string; page?: string }>;
}) {
  await requirePageSession();

  const resolvedSearchParams = await searchParams;
  const page = parsePageParam(resolvedSearchParams.page);
  const query = (resolvedSearchParams.query || "").trim().slice(0, 100);
  const res = await searchProducts(query, page);

  async function handleSearch(formData: FormData) {
    "use server";
    await requirePageSession();
    const raw = formData.get("q");
    const q = typeof raw === "string" ? raw.trim().slice(0, 100) : "";
    if (q) {
      redirect(`/products?query=${encodeURIComponent(q)}`);
    } else {
      redirect("/products");
    }
  }

  const products = res.data?.items ?? [];
  const totalPages = res.data?.total_pages ?? null;
  const hasNext =
    totalPages !== null
      ? page < totalPages
      : res.data !== undefined && products.length >= res.data.per_page;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center space-y-4 sm:space-y-0">
        <div>
          <h1 className="text-3xl font-bold leading-tight text-gray-900">
            Products
          </h1>
          <p className="mt-2 text-sm text-gray-600">
            Search and view normalized WooCommerce products.
          </p>
        </div>
        <form action={handleSearch} className="flex w-full sm:w-auto">
          <label htmlFor="product-search" className="sr-only">
            Search products
          </label>
          <input
            id="product-search"
            type="text"
            name="q"
            maxLength={100}
            defaultValue={query}
            placeholder="Search products..."
            className="shadow-sm focus:ring-indigo-500 focus:border-indigo-500 block w-full sm:w-64 sm:text-sm border-gray-300 rounded-l-md px-4 py-2 border"
          />
          <button
            type="submit"
            className="-ml-px relative inline-flex items-center space-x-2 px-4 py-2 border border-gray-300 text-sm font-medium rounded-r-md text-gray-700 bg-gray-50 hover:bg-gray-100"
          >
            Search
          </button>
        </form>
      </div>

      {res.error ? (
        <ErrorBanner
          title="Error loading products"
          message={res.error}
          code={res.code}
          requestId={res.requestId}
        />
      ) : (
        <div className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden">
          {products.length === 0 ? (
            <div className="text-center py-12">
              <p className="text-sm text-gray-500">No products found.</p>
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-gray-200">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        ID
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Name
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        SKU
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Price
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Stock
                      </th>
                      <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Action
                      </th>
                    </tr>
                  </thead>
                  <tbody className="bg-white divide-y divide-gray-200">
                    {products.map((product: ProductSummary) => (
                      <tr key={product.id}>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {product.id}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">
                          {product.name}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {product.sku || "-"}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {product.price}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {product.stock_status === "instock" ? (
                            <span className="text-green-600 font-medium">
                              In Stock
                              {product.stock_quantity !== null
                                ? ` (${product.stock_quantity})`
                                : ""}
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
                            View details
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="bg-gray-50 px-4 py-3 border-t border-gray-200 flex items-center justify-between sm:px-6">
                <div className="flex-1 flex justify-between sm:hidden">
                  <Link
                    href={page > 1 ? buildProductsHref(page - 1, query) : "#"}
                    aria-disabled={page <= 1}
                    className={`relative inline-flex items-center px-4 py-2 border border-gray-300 text-sm font-medium rounded-md text-gray-700 bg-white hover:bg-gray-50 ${
                      page <= 1 ? "pointer-events-none opacity-50" : ""
                    }`}
                  >
                    Previous
                  </Link>
                  <Link
                    href={hasNext ? buildProductsHref(page + 1, query) : "#"}
                    aria-disabled={!hasNext}
                    className={`ml-3 relative inline-flex items-center px-4 py-2 border border-gray-300 text-sm font-medium rounded-md text-gray-700 bg-white hover:bg-gray-50 ${
                      !hasNext ? "pointer-events-none opacity-50" : ""
                    }`}
                  >
                    Next
                  </Link>
                </div>
                <div className="hidden sm:flex-1 sm:flex sm:items-center sm:justify-between">
                  <div>
                    <p className="text-sm text-gray-700">
                      Showing page <span className="font-medium">{page}</span>
                      {totalPages !== null ? ` of ${totalPages}` : ""}
                    </p>
                  </div>
                  <div>
                    <nav
                      className="relative z-0 inline-flex rounded-md shadow-sm -space-x-px"
                      aria-label="Pagination"
                    >
                      <Link
                        href={
                          page > 1 ? buildProductsHref(page - 1, query) : "#"
                        }
                        aria-disabled={page <= 1}
                        className={`relative inline-flex items-center px-3 py-2 rounded-l-md border border-gray-300 bg-white text-sm font-medium text-gray-500 hover:bg-gray-50 ${
                          page <= 1 ? "pointer-events-none opacity-50" : ""
                        }`}
                      >
                        Previous
                      </Link>
                      <Link
                        href={hasNext ? buildProductsHref(page + 1, query) : "#"}
                        aria-disabled={!hasNext}
                        className={`relative inline-flex items-center px-3 py-2 rounded-r-md border border-gray-300 bg-white text-sm font-medium text-gray-500 hover:bg-gray-50 ${
                          !hasNext ? "pointer-events-none opacity-50" : ""
                        }`}
                      >
                        Next
                      </Link>
                    </nav>
                  </div>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
