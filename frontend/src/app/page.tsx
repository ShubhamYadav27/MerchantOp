import Link from "next/link";
import DiagnosticsPanel from "@/components/DiagnosticsPanel";
import ErrorBanner from "@/components/ErrorBanner";
import { getDiagnostics, getOrders } from "@/lib/api";
import { requirePageSession } from "@/lib/auth";
import type { OrderSummary } from "@/lib/types";
import { formatNullableDate } from "@/lib/validation";

export default async function Dashboard() {
  await requirePageSession();

  const [diagRes, ordersRes] = await Promise.all([
    getDiagnostics(),
    getOrders(1, 5),
  ]);

  const diagnostics = diagRes.data;
  const isBackendHealthy = diagnostics?.liveness.state === "reachable";
  const isWcHealthy = diagnostics?.woocommerce.state === "connected";
  const orders = ordersRes.data?.items ?? [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold leading-tight text-gray-900">
          Dashboard
        </h1>
        <p className="mt-2 text-sm text-gray-600">
          Read-only merchant operations overview and self-hosted diagnostics.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
        <div className="bg-white overflow-hidden shadow rounded-lg border border-gray-200">
          <div className="p-5">
            <div className="flex items-center">
              <div className="flex-shrink-0">
                <div
                  className={`h-4 w-4 rounded-full ${
                    isBackendHealthy ? "bg-green-500" : "bg-red-500"
                  }`}
                />
              </div>
              <div className="ml-5 w-0 flex-1">
                <dl>
                  <dt className="text-sm font-medium text-gray-500 truncate">
                    Backend API (/health)
                  </dt>
                  <dd className="text-lg font-medium text-gray-900">
                    {isBackendHealthy ? "Reachable" : "Unavailable"}
                  </dd>
                </dl>
              </div>
            </div>
          </div>
        </div>

        <div className="bg-white overflow-hidden shadow rounded-lg border border-gray-200">
          <div className="p-5">
            <div className="flex items-center">
              <div className="flex-shrink-0">
                <div
                  className={`h-4 w-4 rounded-full ${
                    isWcHealthy ? "bg-green-500" : "bg-red-500"
                  }`}
                />
              </div>
              <div className="ml-5 w-0 flex-1">
                <dl>
                  <dt className="text-sm font-medium text-gray-500 truncate">
                    WooCommerce
                  </dt>
                  <dd className="text-lg font-medium text-gray-900">
                    {isWcHealthy
                      ? "Connected"
                      : diagnostics?.woocommerce.state === "misconfigured"
                        ? "Not Configured"
                        : "Disconnected"}
                  </dd>
                </dl>
              </div>
            </div>
          </div>
        </div>

        <div className="bg-white overflow-hidden shadow rounded-lg border border-gray-200">
          <div className="p-5">
            <div className="flex items-center">
              <div className="flex-shrink-0">
                <svg
                  className="h-6 w-6 text-indigo-600"
                  fill="none"
                  viewBox="0 0 24 24"
                  strokeWidth="1.5"
                  stroke="currentColor"
                  aria-hidden="true"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M11.42 15.17L17.25 21A2.652 2.652 0 0021 17.25l-5.877-5.877M11.42 15.17l2.492-3.053c.217-.266.358-.58.358-.909 0-1.025-.83-1.857-1.857-1.857-.329 0-.643.141-.909.358l-3.053 2.492-3.923-.435a1.857 1.857 0 00-2.023 2.023l.435 3.923-2.492 3.053c-.217.266-.358.58-.358.909 0 1.025.83 1.857 1.857 1.857.329 0 .643-.141.909-.358l3.053-2.492 3.923.435a1.857 1.857 0 002.023-2.023l-.435-3.923z"
                  />
                </svg>
              </div>
              <div className="ml-5 w-0 flex-1">
                <dl>
                  <dt className="text-sm font-medium text-gray-500 truncate">
                    Available MCP Tools
                  </dt>
                  <dd className="text-lg font-medium text-gray-900">5</dd>
                </dl>
              </div>
            </div>
          </div>
        </div>

        <div className="bg-white overflow-hidden shadow rounded-lg border border-gray-200">
          <div className="p-5">
            <div className="flex items-center">
              <div className="flex-shrink-0">
                <svg
                  className="h-6 w-6 text-green-600"
                  fill="none"
                  viewBox="0 0 24 24"
                  strokeWidth="1.5"
                  stroke="currentColor"
                  aria-hidden="true"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M16.5 10.5V6.75a4.5 4.5 0 10-9 0v3.75m-.75 11.25h10.5a2.25 2.25 0 002.25-2.25v-6.75a2.25 2.25 0 00-2.25-2.25H6.75a2.25 2.25 0 00-2.25 2.25v6.75a2.25 2.25 0 002.25 2.25z"
                  />
                </svg>
              </div>
              <div className="ml-5 w-0 flex-1">
                <dl>
                  <dt className="text-sm font-medium text-gray-500 truncate">
                    Data Mode
                  </dt>
                  <dd className="text-lg font-medium text-gray-900">
                    Read-Only
                  </dd>
                </dl>
              </div>
            </div>
          </div>
        </div>
      </div>

      {diagnostics && <DiagnosticsPanel report={diagnostics} />}

      <div className="bg-white shadow sm:rounded-lg border border-gray-200">
        <div className="px-4 py-5 sm:px-6 border-b border-gray-200 flex justify-between items-center">
          <h2 className="text-lg leading-6 font-medium text-gray-900">
            Recent Data Snapshot
          </h2>
          <Link
            href="/orders"
            className="text-sm text-indigo-600 hover:text-indigo-900"
          >
            View all orders
          </Link>
        </div>
        <div className="px-4 py-5 sm:p-6">
          {ordersRes.error ? (
            <ErrorBanner
              title="Unable to load recent orders"
              message={ordersRes.error}
              code={ordersRes.code}
              requestId={ordersRes.requestId}
            />
          ) : orders.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <th
                      scope="col"
                      className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider"
                    >
                      Order ID
                    </th>
                    <th
                      scope="col"
                      className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider"
                    >
                      Status
                    </th>
                    <th
                      scope="col"
                      className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider"
                    >
                      Date
                    </th>
                    <th
                      scope="col"
                      className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider"
                    >
                      Total
                    </th>
                  </tr>
                </thead>
                <tbody className="bg-white divide-y divide-gray-200">
                  {orders.slice(0, 5).map((order: OrderSummary) => (
                    <tr key={order.id}>
                      <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">
                        <Link
                          href={`/orders/${order.id}`}
                          className="text-indigo-600 hover:text-indigo-900"
                        >
                          #{order.id}
                        </Link>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-800 capitalize">
                          {order.status}
                        </span>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {formatNullableDate(order.date_created, "date")}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {order.total} {order.currency}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="text-center py-12">
              <p className="text-sm text-gray-500">No merchant data loaded.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
