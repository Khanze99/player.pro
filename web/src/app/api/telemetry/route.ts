import { API_URL } from "@/lib/env";
import { getAccessToken } from "@/lib/session";

export async function POST(request: Request) {
  const token = await getAccessToken();
  if (!token) return new Response(null, { status: 401 });
  if (request.headers.get("content-type") !== "application/json" ||
      request.headers.get("sec-fetch-site") === "cross-site") {
    return new Response(null, { status: 403 });
  }
  const body = await request.json().catch(() => null);
  const event = body?.event;
  if (!["active", "js_error", "unhandled_rejection"].includes(event)) {
    return new Response(null, { status: 400 });
  }
  try {
    const result = await fetch(`${API_URL}/api/v1/telemetry/events`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify({ event, platform: "web" }),
      signal: AbortSignal.timeout(3000),
    });
    return new Response(null, { status: result.status });
  } catch {
    return new Response(null, { status: 503 });
  }
}
