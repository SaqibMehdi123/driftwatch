import { NextResponse } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.DW_BACKEND_URL || "http://127.0.0.1:8000";

/**
 * Admin proxy for POST /api/v1/watch/simulate-release.
 *
 * The admin key (X-Admin-Key) lives server-side only; the caller must still
 * present a valid org token, which we verify against the backend before
 * forwarding. This keeps the admin credential out of the browser.
 */
export async function POST(request: Request) {
  const auth = request.headers.get("authorization");
  if (!auth || !auth.startsWith("Bearer ")) {
    return NextResponse.json({ error: "missing bearer token" }, { status: 401 });
  }

  const me = await fetch(`${backend}/api/v1/orgs/me`, {
    headers: { authorization: auth },
    cache: "no-store",
  });
  if (!me.ok) {
    return NextResponse.json({ error: "invalid token" }, { status: 401 });
  }

  const adminKey = process.env.DW_ADMIN_API_KEY;
  if (!adminKey) {
    return NextResponse.json(
      { error: "simulate-release is not configured on this server" },
      { status: 503 },
    );
  }

  let body: Record<string, unknown>;
  try {
    body = (await request.json()) as Record<string, unknown>;
  } catch {
    return NextResponse.json({ error: "invalid JSON body" }, { status: 400 });
  }

  const res = await fetch(`${backend}/api/v1/watch/simulate-release`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "X-Admin-Key": adminKey,
    },
    body: JSON.stringify(body),
    cache: "no-store",
  });

  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  return NextResponse.json(data, { status: res.status });
}
