export default function SecurityPage() {
  const securityItems = [
    { name: "MCP Transport", value: "Streamable HTTP", secure: true },
    { name: "Endpoint", value: "/mcp", secure: true },
    { name: "Operations", value: "Read-only", secure: true },
    { name: "Allowed MCP tools", value: "5", secure: true },
    { name: "Credentials", value: "Server-side only", secure: true },
    { name: "Arbitrary URLs", value: "Blocked", secure: true },
    { name: "Write operations", value: "Disabled", secure: true },
    { name: "Rate limiting", value: "Enabled", secure: true },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold leading-tight text-gray-900">Security & Connection Status</h1>
        <p className="mt-2 text-sm text-gray-600">Technical security parameters for the MerchantOp MCP Connector.</p>
      </div>

      <div className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden">
        <div className="px-4 py-5 sm:px-6 bg-gray-50 border-b border-gray-200">
          <h3 className="text-lg leading-6 font-medium text-gray-900">System Architecture Enforcements</h3>
        </div>
        <div className="px-4 py-5 sm:p-0">
          <dl className="sm:divide-y sm:divide-gray-200">
            {securityItems.map((item, idx) => (
              <div key={idx} className="py-4 sm:py-5 sm:grid sm:grid-cols-3 sm:gap-4 sm:px-6">
                <dt className="text-sm font-medium text-gray-500">{item.name}</dt>
                <dd className="mt-1 text-sm text-gray-900 sm:mt-0 sm:col-span-2 flex items-center space-x-2">
                  <span className="font-semibold">{item.value}</span>
                  {item.secure && (
                    <svg className="h-5 w-5 text-green-500" fill="currentColor" viewBox="0 0 20 20">
                      <path fillRule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clipRule="evenodd" />
                    </svg>
                  )}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      </div>

      <div className="rounded-md bg-yellow-50 p-4 border border-yellow-200">
        <div className="flex">
          <div className="flex-shrink-0">
            <svg className="h-5 w-5 text-yellow-400" fill="currentColor" viewBox="0 0 20 20">
              <path fillRule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clipRule="evenodd" />
            </svg>
          </div>
          <div className="ml-3">
            <h3 className="text-sm font-medium text-yellow-800">Security Isolation Notice</h3>
            <div className="mt-2 text-sm text-yellow-700">
              <p>
                The frontend browser application never connects directly to the WooCommerce API or the /mcp endpoint. 
                All operations are securely proxied through the MerchantOp Service Layer where PII is stripped and schemas are enforced.
                WooCommerce API keys are strictly server-side only and never exposed to the client.
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
