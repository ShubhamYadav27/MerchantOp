import Link from "next/link";
import ErrorBanner from "@/components/ErrorBanner";
import { getOrders } from "@/lib/api";
import { requirePageSession } from "@/lib/auth";
import type { OrderSummary } from "@/lib/types";
import { formatNullableDate, parsePageParam } from "@/lib/validation";

export default async function OrdersPage({
  searchParams,
}: {
  searchParams: Promise<{ page?: string }>;
}) {
  await requirePageSession();

  const resolvedSearchParams = await searchParams;
  const page = parsePageParam(resolvedSearchParams.page);
  const res = await getOrders(page);

  const orders = res.data?.items ?? [];
  const totalPages = res.data?.total_pages ?? null;
  const hasNext =
    totalPages !== null
      ? page < totalPages
      : res.data !== undefined && orders.length >= res.data.per_page;

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <div>
          <h1 className="text-3xl font-bold leading-tight text-gray-900">
            Orders
          </h1>
          <p className="mt-2 text-sm text-gray-600">
            Read-only view of normalized WooCommerce orders.
          </p>
        </div>
      </div>

      {res.error ? (
        <ErrorBanner
          title="Error loading orders"
          message={res.error}
          code={res.code}
          requestId={res.requestId}
        />
      ) : (
        <div className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden">
          {orders.length === 0 ? (
            <div className="text-center py-12">
              <p className="text-sm text-gray-500">No orders found.</p>
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-gray-200">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Order ID
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Status
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Date
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Items
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Total
                      </th>
                      <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Action
                      </th>
                    </tr>
                  </thead>
                  <tbody className="bg-white divide-y divide-gray-200">
                    {orders.map((order: OrderSummary) => (
                      <tr key={order.id}>
                        <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">
                          #{order.id}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-800 capitalize">
                            {order.status}
                          </span>
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {formatNullableDate(order.date_created)}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {order.line_items_count}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {order.total} {order.currency}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-right text-sm font-medium">
                          <Link
                            href={`/orders/${order.id}`}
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

              <div className="bg-gray-50 px-4 py-3 border-t border-gray-200 sm:px-6 flex items-center justify-between">
                <div className="flex-1 flex justify-between sm:hidden">
                  <Link
                    href={page > 1 ? `/orders?page=${page - 1}` : "#"}
                    aria-disabled={page <= 1}
                    className={`relative inline-flex items-center px-4 py-2 border border-gray-300 text-sm font-medium rounded-md text-gray-700 bg-white hover:bg-gray-50 ${
                      page <= 1 ? "pointer-events-none opacity-50" : ""
                    }`}
                  >
                    Previous
                  </Link>
                  <Link
                    href={hasNext ? `/orders?page=${page + 1}` : "#"}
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
                        href={page > 1 ? `/orders?page=${page - 1}` : "#"}
                        aria-disabled={page <= 1}
                        className={`relative inline-flex items-center px-3 py-2 rounded-l-md border border-gray-300 bg-white text-sm font-medium text-gray-500 hover:bg-gray-50 ${
                          page <= 1 ? "pointer-events-none opacity-50" : ""
                        }`}
                      >
                        Previous
                      </Link>
                      <Link
                        href={hasNext ? `/orders?page=${page + 1}` : "#"}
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
