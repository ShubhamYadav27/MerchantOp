interface LoadingSkeletonProps {
  titleWidth?: string;
  cards?: number;
  rows?: number;
}

export default function LoadingSkeleton({
  titleWidth = "w-48",
  cards = 0,
  rows = 5,
}: LoadingSkeletonProps) {
  return (
    <div
      role="status"
      aria-label="Loading content"
      className="space-y-6 animate-pulse"
    >
      <div className="space-y-2">
        <div className={`h-8 bg-gray-200 rounded ${titleWidth}`} />
        <div className="h-4 bg-gray-200 rounded w-72" />
      </div>

      {cards > 0 && (
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: cards }).map((_, idx) => (
            <div
              key={idx}
              className="bg-white shadow rounded-lg border border-gray-200 p-5 space-y-3"
            >
              <div className="h-4 bg-gray-200 rounded w-24" />
              <div className="h-6 bg-gray-200 rounded w-32" />
            </div>
          ))}
        </div>
      )}

      <div className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden">
        <div className="px-6 py-4 border-b border-gray-200">
          <div className="h-5 bg-gray-200 rounded w-40" />
        </div>
        <div className="divide-y divide-gray-200">
          {Array.from({ length: rows }).map((_, idx) => (
            <div key={idx} className="px-6 py-4 flex justify-between gap-4">
              <div className="h-4 bg-gray-200 rounded w-1/3" />
              <div className="h-4 bg-gray-200 rounded w-1/4" />
              <div className="h-4 bg-gray-200 rounded w-1/6" />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
