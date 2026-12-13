interface ErrorBannerProps {
  title: string;
  message: string;
  code?: string;
  requestId?: string;
}

export default function ErrorBanner({
  title,
  message,
  code,
  requestId,
}: ErrorBannerProps) {
  return (
    <div
      role="alert"
      className="bg-red-50 border border-red-200 rounded-md p-4 space-y-1"
    >
      <p className="text-red-800 font-medium">
        {title}: {message}
      </p>
      {(code || requestId) && (
        <p className="text-red-700 text-xs">
          {code ? `Code: ${code}` : ""}
          {code && requestId ? " | " : ""}
          {requestId ? `Request ID: ${requestId}` : ""}
        </p>
      )}
    </div>
  );
}
