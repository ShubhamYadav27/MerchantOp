import { NextRequest, NextResponse } from "next/server";
import { validateSameOriginPost } from "@/lib/csrf";
import {
  SESSION_COOKIE_NAME,
  buildClearedSessionCookieOptions,
} from "@/lib/session";

export async function POST(request: NextRequest) {
  const csrf = validateSameOriginPost(request);
  if (!csrf.ok) {
    return NextResponse.json({ error: "Forbidden" }, { status: 403 });
  }

  const response = NextResponse.json({ ok: true }, { status: 200 });
  response.cookies.set(
    SESSION_COOKIE_NAME,
    "",
    buildClearedSessionCookieOptions()
  );
  return response;
}
