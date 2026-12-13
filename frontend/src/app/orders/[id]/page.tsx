import Link from "next/link";
import ErrorBanner from "@/components/ErrorBanner";
import { getOrder } from "@/lib/api";
import { requirePageSession } from "@/lib/auth";
import type { OrderLineItem } from "@/lib/types";
import { formatNullableDate, parsePositiveIntId } from "@/lib/validation";

export default async function OrderDetail({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  await requirePageSession();

  const resolvedParams = await params;
  const orderId = parsePositiveIntId(resolvedParams.id);

  if (orderId === null) {
    return (
      <div className="space-y-4">
        <ErrorBanner
          title="Invalid Order ID"
          message="Order ID must be a positive integer."
          code="VALIDATION_ERROR"
        />
        <Link
          href="/orders"
          className="inline-block text-indigo-600 hover:text-indigo-900 text-sm"
        >
          &larr; Back to Orders
        </Link>
      </div>
    );
  }

  const res = await getOrder(String(orderId));

  if (res.error || !res.data) {
    return (
      <div className="space-y-4">
        <ErrorBanner
          title={`Error loading order #${orderId}`}
          message={res.error || "Order data unavailable."}
          code={res.code}
          requestId={res.requestId}
        />
        <Link
          href="/orders"
          className="inline-block text-indigo-600 hover:text-indigo-900 text-sm"
        >
          &larr; Back to Orders
        </Link>
      </div>
    );
  }

  const order = res.data;

  return (
    <div className="space-y-6">
      <div className="flex items-center space-x-4">
        <Link
          href="/orders"
          aria-label="Back to orders"
          className="text-gray-500 hover:text-gray-700"
        >
          <svg
            className="h-6 w-6"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            aria-hidden="true"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M10 19l-7-7m0 0l7-7m-7 7h18"
            />
          </svg>
        </Link>
        <h1 className="text-3xl font-bold leading-tight text-gray-900">
          Order #{order.id}
        </h1>
        <span className="inline-flex items-center px-3 py-1 rounded-full text-sm font-medium bg-gray-100 text-gray-800 capitalize">
          {order.status}
        </span>
      </div>

      <div className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden">
        <div className="px-4 py-5 sm:px-6">
          <h2 className="text-lg leading-6 font-medium text-gray-900">
            Order Summary
          </h2>
          <p className="mt-1 max-w-2xl text-sm text-gray-500">
            Normalized details returned by MerchantOp MCP Connector.
          </p>
        </div>
        <div className="border-t border-gray-200 px-4 py-5 sm:p-0">
          <dl className="sm:divide-y sm:divide-gray-200">
            <div className="py-4 sm:py-5 sm:grid sm:grid-cols-3 sm:gap-4 sm:px-6">
              <dt className="text-sm font-medium text-gray-500">
                Date Created
              </dt>
              <dd className="mt-1 text-sm text-gray-900 sm:mt-0 sm:col-span-2">
                {formatNullableDate(order.date_created)}
              </dd>
            </div>
            <div className="py-4 sm:py-5 sm:grid sm:grid-cols-3 sm:gap-4 sm:px-6">
              <dt className="text-sm font-medium text-gray-500">Total</dt>
              <dd className="mt-1 text-sm text-gray-900 sm:mt-0 sm:col-span-2">
                {order.total} {order.currency}
              </dd>
            </div>
            <div className="py-4 sm:py-5 sm:grid sm:grid-cols-3 sm:gap-4 sm:px-6">
              <dt className="text-sm font-medium text-gray-500">
                Payment Method
              </dt>
              <dd className="mt-1 text-sm text-gray-900 sm:mt-0 sm:col-span-2">
                {order.payment_method_title || order.payment_method || "N/A"}
              </dd>
            </div>
            <div className="py-4 sm:py-5 sm:grid sm:grid-cols-3 sm:gap-4 sm:px-6">
              <dt className="text-sm font-medium text-gray-500">Line Items</dt>
              <dd className="mt-1 text-sm text-gray-900 sm:mt-0 sm:col-span-2">
                {order.line_items_count}
              </dd>
            </div>
            {order.customer_id > 0 && (
              <div className="py-4 sm:py-5 sm:grid sm:grid-cols-3 sm:gap-4 sm:px-6">
                <dt className="text-sm font-medium text-gray-500">
                  Customer Reference ID
                </dt>
                <dd className="mt-1 text-sm text-gray-900 sm:mt-0 sm:col-span-2">
                  {order.customer_id}
                </dd>
              </div>
            )}
          </dl>
        </div>
      </div>

      <div className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden">
        <div className="px-4 py-5 sm:px-6">
          <h2 className="text-lg leading-6 font-medium text-gray-900">
            Line Items
          </h2>
        </div>
        <div className="border-t border-gray-200 overflow-x-auto">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Product ID
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Name
                </th>
                <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Quantity
                </th>
                <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Total
                </th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {order.line_items.map((item: OrderLineItem, idx: number) => (
                <tr key={`${item.product_id}-${idx}`}>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                    {item.product_id > 0 ? (
                      <Link
                        href={`/products/${item.product_id}`}
                        className="text-indigo-600 hover:text-indigo-900"
                      >
                        {item.product_id}
                      </Link>
                    ) : (
                      "N/A"
                    )}
                  </td>
                  <td className="px-6 py-4 text-sm font-medium text-gray-900">
                    {item.name}
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500 text-right">
                    {item.quantity}
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500 text-right">
                    {item.total} {order.currency}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="rounded-md bg-blue-50 p-4">
        <p className="text-sm text-blue-700">
          Customer PII (email, phone, billing/shipping addresses) is explicitly
          stripped by the MerchantOp service layer.
        </p>
      </div>
    </div>
  );
}
