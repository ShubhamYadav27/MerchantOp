import type { DiagnosticCheck, DiagnosticState, DiagnosticsReport } from "@/lib/types";
import { formatNullableDate } from "@/lib/validation";

function badgeMeta(state: DiagnosticState): { text: string; classes: string } {
  switch (state) {
    case "reachable":
    case "ready":
    case "connected":
      return {
        text: state === "connected" ? "Connected" : state === "ready" ? "Ready" : "Reachable",
        classes: "bg-green-100 text-green-800",
      };
    case "auth_required":
      return {
        text: "Authentication Required",
        classes: "bg-indigo-100 text-indigo-800",
      };
    case "not_ready":
    case "misconfigured":
    case "rate_limited":
      return {
        text:
          state === "not_ready"
            ? "Not Ready"
            : state === "misconfigured"
              ? "Misconfigured"
              : "Rate Limited",
        classes: "bg-yellow-100 text-yellow-800",
      };
    case "backend_auth_failed":
      return {
        text: "Backend Auth Failed",
        classes: "bg-red-100 text-red-800",
      };
    case "auth_failed":
    case "timeout":
    case "unavailable":
      return {
        text:
          state === "auth_failed"
            ? "Auth Failed"
            : state === "timeout"
              ? "Timed Out"
              : "Unavailable",
        classes: "bg-red-100 text-red-800",
      };
    default:
      return {
        text: "Status Unknown",
        classes: "bg-gray-100 text-gray-800",
      };
  }
}

function DiagnosticRow({ item }: { item: DiagnosticCheck }) {
  const badge = badgeMeta(item.state);
  return (
    <div className="py-4 sm:py-5 sm:grid sm:grid-cols-3 sm:gap-4 sm:px-6 px-4">
      <dt className="text-sm font-medium text-gray-700">{item.label}</dt>
      <dd className="mt-1 text-sm text-gray-900 sm:mt-0 sm:col-span-2 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${badge.classes}`}
          >
            {badge.text}
          </span>
          <span className="text-xs text-gray-500">
            Checked: {formatNullableDate(item.checkedAt)}
          </span>
          {item.requestId && (
            <span className="text-xs text-gray-500 font-mono">
              Request ID: {item.requestId}
            </span>
          )}
        </div>
        <p className="text-sm text-gray-600">{item.summary}</p>
      </dd>
    </div>
  );
}

export default function DiagnosticsPanel({
  report,
}: {
  report: DiagnosticsReport;
}) {
  return (
    <section
      aria-label="Connection Diagnostics"
      className="bg-white shadow sm:rounded-lg border border-gray-200 overflow-hidden"
    >
      <div className="px-4 py-5 sm:px-6 bg-gray-50 border-b border-gray-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h2 className="text-lg leading-6 font-medium text-gray-900">
            Connection Diagnostics
          </h2>
          <p className="mt-1 text-sm text-gray-600">
            Live server-side probes against backend health, configuration readiness, WooCommerce read-only API, and canonical /mcp.
          </p>
        </div>
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-700 self-start sm:self-auto">
          Server-Side Probed
        </span>
      </div>
      <dl className="divide-y divide-gray-200">
        <DiagnosticRow item={report.liveness} />
        <DiagnosticRow item={report.readiness} />
        <DiagnosticRow item={report.woocommerce} />
        <DiagnosticRow item={report.mcp} />
      </dl>
    </section>
  );
}
