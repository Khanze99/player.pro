import { API_URL } from "@/lib/env";
import { getAccessToken } from "@/lib/session";

type Context = { params: Promise<{ athleteId: string }> };
const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i;

export async function GET(_request: Request, context: Context) {
  const token = await getAccessToken();
  if (!token) return new Response(null, { status: 401 });
  const { athleteId } = await context.params;
  if (!uuid.test(athleteId)) return new Response(null, { status: 400 });
  const res = await fetch(`${API_URL}/api/v1/users/${athleteId}/avatar`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  return new Response(res.ok ? res.body : null, {
    status: res.status,
    headers: { "Content-Type": "image/webp", "Cache-Control": "private, no-store" },
  });
}

export async function PUT(request: Request, context: Context) {
  const token = await getAccessToken();
  if (!token) return new Response(null, { status: 401 });
  const { athleteId } = await context.params;
  const teamId = new URL(request.url).searchParams.get("teamId") ?? "";
  if (!uuid.test(athleteId) || !uuid.test(teamId)) return new Response(null, { status: 400 });
  const type = request.headers.get("content-type") ?? "";
  if (!type.startsWith("multipart/form-data;")) return new Response(null, { status: 415 });
  const length = Number(request.headers.get("content-length"));
  if (!length || length > 6 * 1024 * 1024) return new Response(null, { status: 413 });

  const res = await fetch(`${API_URL}/api/v1/teams/${teamId}/members/${athleteId}/avatar`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": type },
    body: await request.arrayBuffer(),
    cache: "no-store",
  });
  return new Response(null, { status: res.status });
}
