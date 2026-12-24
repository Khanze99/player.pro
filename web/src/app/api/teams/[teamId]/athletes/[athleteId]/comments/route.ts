import { api, ApiError } from "@/lib/api";
import { getAccessToken } from "@/lib/session";

export async function PUT(request: Request, context: { params: Promise<{ teamId: string; athleteId: string }> }) {
  const token = await getAccessToken();
  if (!token) return new Response(null, { status: 401 });
  const { teamId, athleteId } = await context.params;
  const body = await request.json().catch(() => null);
  if (!/^[\da-f-]{36}$/i.test(teamId) || !/^[\da-f-]{36}$/i.test(athleteId) ||
      typeof body?.day !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(body.day) || typeof body.text !== "string") {
    return new Response(null, { status: 400 });
  }
  try {
    await api.saveDailyComment(teamId, athleteId, body.day, body.text, token);
    return new Response(null, { status: 204 });
  } catch (error) {
    return new Response(null, { status: error instanceof ApiError ? error.status : 502 });
  }
}
