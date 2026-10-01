import { getHealth, getOrders } from "@/lib/api";
import Link from "next/link";

export default async function Dashboard() {
  const healthRes = await getHealth();
  const ordersRes = await getOrders(1);

  const isBackendHealthy = healthRes.status === 200;
  const isWcHealthy = ordersRes.status === 200;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold leading-tight text-gray-900">Dashboard</h1>
        <p className="mt-2 text-sm text-gray-600">Overview of the MerchantOp MCP Connector status.</p>
      </div>

      <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
        {/* Backend Health */}
        <div className="bg-white overflow-hidden shadow rounded-lg border border-gray-200">
          <div className="p-5">
            <div className="flex items-center">
              <div className="flex-shrink-0">
                <div className={`h-4 w-4 rounded-full ${isBackendHealthy ? 'bg-green-500' : 'bg-red-500'}`}></div>
              </div>
              <div className="ml-5 w-0 flex-1">
                <dl>
                  <dt className="text-sm font-medium text-gray-500 truncate">MCP Server</dt>
                  <dd className="text-lg font-medium text-gray-900">{isBackendHealthy ? "Connected" : "Offline"}</dd>
                </dl>
              </div>
            </div>
          </div>
        </div>

        {/* WooCommerce Connection */}
        <div className="bg-white overflow-hidden shadow rounded-lg border border-gray-200">
          <div className="p-5">
            <div className="flex items-center">
              <div className="flex-shrink-0">
                <div className={`h-4 w-4 rounded-full ${isWcHealthy ? 'bg-green-500' : 'bg-red-500'}`}></div>
              </div>
              <div className="ml-5 w-0 flex-1">
                <dl>
                  <dt className="text-sm font-medium text-gray-500 truncate">WooCommerce</dt>
                  <dd className="text-lg font-medium text-gray-900">{isWcHealthy ? "Connected" : "API Error"}</dd>
                </dl>
              </div>
            </div>
          </div>
        </div>

        {/* MCP Status */}
        <div className="bg-white overflow-hidden shadow rounded-lg border border-gray-200">
          <div className="p-5">
            <div className="flex items-center">
              <div className="flex-shrink-0">
                <svg className="h-6 w-6 text-indigo-600" fill="none" viewBox="0 0 24 24" strokeWidth="1.5" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M11.42 15.17L17.25 21A2.652 2.652 0 0021 17.25l-5.877-5.877M11.42 15.17l2.492-3.053c.217-.266.358-.58.358-.909 0-1.025-.83-1.857-1.857-1.857-.329 0-.643.141-.909.358l-3.053 2.492-3.923-.435a1.857 1.857 0 00-2.023 2.023l.435 3.923-2.492 3.053c-.217.266-.358.58-.358.909 0 1.025.83 1.857 1.857 1.857.329 0 .643-.141.909-.358l3.053-2.492 3.923.435a1.857 1.857 0 002.023-2.023l-.435-3.923z" />
                </svg>
              </div>
              <div className="ml-5 w-0 flex-1">
                <dl>
                  <dt className="text-sm font-medium text-gray-500 truncate">Available Tools</dt>
                  <dd className="text-lg font-medium text-gray-900">5</dd>
                </dl>
              </div>
            </div>
          </div>
        </div>

        {/* Read-Only Status */}
        <div className="bg-white overflow-hidden shadow rounded-lg border border-gray-200">
          <div className="p-5">
            <div className="flex items-center">
              <div className="flex-shrink-0">
                <svg className="h-6 w-6 text-green-600" fill="none" viewBox="0 0 24 24" strokeWidth="1.5" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M16.5 10.5V6.75a4.5 4.5 0 10-9 0v3.75m-.75 11.25h10.5a2.25 2.25 0 002.25-2.25v-6.75a2.25 2.25 0 00-2.25-2.25H6.75a2.25 2.25 0 00-2.25 2.25v6.75a2.25 2.25 0 002.25 2.25z" />
                </svg>
              </div>
              <div className="ml-5 w-0 flex-1">
                <dl>
                  <dt className="text-sm font-medium text-gray-500 truncate">Data Mode</dt>
                  <dd className="text-lg font-medium text-gray-900">Read-Only</dd>
                </dl>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="bg-white shadow sm:rounded-lg border border-gray-200">
        <div className="px-4 py-5 sm:px-6 border-b border-gray-200 flex justify-between items-center">
          <h3 className="text-lg leading-6 font-medium text-gray-900">Recent Data Snapshot</h3>
          <Link href="/orders" className="text-sm text-indigo-600 hover:text-indigo-900">View all orders</Link>
        </div>
        <div className="px-4 py-5 sm:p-6">
          {ordersRes.status === 200 && ordersRes.data?.items?.length > 0 ? (
            <div className="flex flex-col">
              <div className="-my-2 overflow-x-auto sm:-mx-6 lg:-mx-8">
                <div className="py-2 align-middle inline-block min-w-full sm:px-6 lg:px-8">
                  <div className="shadow overflow-hidden border-b border-gray-200 sm:rounded-lg">
                    <table className="min-w-full divide-y divide-gray-200">
                      <thead className="bg-gray-50">
                        <tr>
                          <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Order ID</th>
                          <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Status</th>
                          <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Date</th>
                          <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Total</th>
                        </tr>
                      </thead>
                      <tbody className="bg-white divide-y divide-gray-200">
                        {ordersRes.data.items.slice(0, 5).map((order: any) => (
                          <tr key={order.id}>
                            <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">#{order.id}</td>
                            <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                              <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-800 capitalize">
                                {order.status}
                              </span>
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">{new Date(order.date_created).toLocaleDateString()}</td>
                            <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">{order.total} {order.currency}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div className="text-center py-12">
              <p className="text-sm text-gray-500">No merchant data loaded or connection error.</p>
              {ordersRes.error && <p className="mt-2 text-sm text-red-500">{ordersRes.error}</p>}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
