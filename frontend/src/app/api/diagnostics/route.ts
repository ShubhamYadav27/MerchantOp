import { NextResponse } from "next/server";
import { getCurrentSession } from "@/lib/auth";
import { getDiagnostics } from "@/lib/api";

export async function GET() {
  const session = await getCurrentSession();
  if (!session) {
    return NextResponse.json(
      { error: "Authentication required" },
      { status: 401 }
    );
  }

  const report = await getDiagnostics();
  if (report.status !== 200 || !report.data) {
    return NextResponse.json(
      { error: report.error || "Unable to run diagnostics" },
      { status: report.status === 401 ? 401 : 502 }
    );
  }

  return NextResponse.json(report.data, { status: 200 });
}
