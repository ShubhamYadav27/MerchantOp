import { getLowStock } from "@/lib/api";
import Link from "next/link";
import { redirect } from "next/navigation";

export default async function LowStockPage({ searchParams }: { searchParams: Promise<{ threshold?: string }> }) {
  const resolvedSearchParams = await searchParams;
  const threshold = resolvedSearchParams.threshold ? parseInt(resolvedSearchParams.threshold, 10) : 5;
  const res = await getLowStock(threshold);

  async function handleFilter(formData: FormData) {
    "use server";
    const t = formData.get("threshold");
    if (t) {
      redirect(`/products/low-stock?threshold=${t}`);
    } else {
      redirect(`/products/low-stock`);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center space-y-4 sm:space-y-0">
        <div>
          <h1 className="text-3xl font-bold leading-tight text-gray-900">Low Stock Intelligence</h1>
          <p className="mt-2 text-sm text-gray-600">Read-only inventory monitoring view.</p>
        </div>
        <form action={handleFilter} className="flex items-center space-x-2">
          <label htmlFor="threshold" className="text-sm font-medium text-gray-700">Threshold:</label>
          <input 
            type="number" 
            name="threshold" 
            id="threshold"
            min="1"
            max="100"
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

      <div className="rounded-md bg-blue-50 p-4">
        <div className="flex">
          <div className="flex-shrink-0">
            <svg className="h-5 w-5 text-blue-400" fill="currentColor" viewBox="0 0 20 20">
              <path fillRule="evenodd" d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7-4a1 1 0 11-2 0 1 1 0 012 0zM9 9a1 1 0 000 2v3a1 1 0 001 1h1a1 1 0 100-2v-3a1 1 0 00-1-1H9z" clipRule="evenodd" />
            </svg>
          </div>
          <div className="ml-3 flex-1 md:flex md:justify-between">
            <p className="text-sm text-blue-700">This is a read-only inventory intelligence view. Inventory updates must be performed directly in WooCommerce or via an approved write-enabled connector.</p>
          </div>
        </div>
      </div>

      {res.error ? (
        <div className="bg-red-50 border border-red-200 rounded-md p-4">
          <p className="text-red-800 font-medium">Error loading low stock products: {res.error}</p>
          <p className="text-red-600 text-sm mt-1">{res.details}</p>
        </div>
      ) : (
        <div className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden">
          {res.data.items.length === 0 ? (
            <div className="text-center py-12">
              <p className="text-sm text-gray-500">No products found below the threshold of {threshold}.</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Product</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">SKU</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Stock Quantity</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Status</th>
                    <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">Action</th>
                  </tr>
                </thead>
                <tbody className="bg-white divide-y divide-gray-200">
                  {res.data.items.map((product: any) => (
                    <tr key={product.id}>
                      <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">{product.name}</td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">{product.sku || '-'}</td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm font-bold text-red-600">{product.stock_quantity}</td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {product.stock_status === 'instock' ? (
                          <span className="text-yellow-600 font-medium">Low Stock</span>
                        ) : (
                          <span className="text-red-600 font-medium">Out of Stock</span>
                        )}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-right text-sm font-medium">
                        <Link href={`/products/${product.id}`} className="text-indigo-600 hover:text-indigo-900">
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
      )}
    </div>
  );
}
