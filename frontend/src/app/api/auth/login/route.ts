import { NextRequest, NextResponse } from "next/server";
import { verifyAdminPasswordFromEnv } from "@/lib/auth-password";
import { validateSameOriginPost } from "@/lib/csrf";
import { loginRateLimiter, resolveLoginClientKey } from "@/lib/login-rate-limit";
import {
  SESSION_COOKIE_NAME,
  buildSessionCookieOptions,
  createSessionToken,
  getSessionTtlSeconds,
} from "@/lib/session";

export async function POST(request: NextRequest) {
  const csrf = validateSameOriginPost(request);
  if (!csrf.ok) {
    return NextResponse.json({ error: "Forbidden" }, { status: 403 });
  }

  const clientKey = resolveLoginClientKey(request);
  const rateState = loginRateLimiter.isBlocked(clientKey);
  if (rateState.blocked) {
    return NextResponse.json(
      { error: "Too many login attempts. Please try again later." },
      {
        status: 429,
        headers: { "Retry-After": String(rateState.retryAfterSeconds) },
      }
    );
  }

  let password = "";
  try {
    const body = (await request.json()) as unknown;
    if (body && typeof body === "object" && "password" in body) {
      const candidate = (body as { password?: unknown }).password;
      if (typeof candidate === "string") {
        password = candidate;
      }
    }
  } catch {
    return NextResponse.json({ error: "Invalid request payload." }, { status: 400 });
  }

  if (!password) {
    loginRateLimiter.recordFailure(clientKey);
    return NextResponse.json(
      { error: "Invalid credentials." },
      { status: 401 }
    );
  }

  const ttlSeconds = getSessionTtlSeconds();
  const check = verifyAdminPasswordFromEnv(password);
  const token =
    check.configured && check.valid
      ? await createSessionToken(Math.floor(Date.now() / 1000), ttlSeconds)
      : null;

  // Fail closed on missing/malformed hash or missing/weak session secret
  // using the exact same generic failure message to prevent configuration probing.
  if (!check.configured || !check.valid || !token) {
    loginRateLimiter.recordFailure(clientKey);
    return NextResponse.json(
      { error: "Invalid credentials." },
      { status: 401 }
    );
  }

  loginRateLimiter.clear(clientKey);

  const response = NextResponse.json({ ok: true }, { status: 200 });
  response.cookies.set(
    SESSION_COOKIE_NAME,
    token,
    buildSessionCookieOptions(ttlSeconds)
  );
  return response;
}
