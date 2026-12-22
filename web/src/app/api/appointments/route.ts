import { NextResponse } from "next/server";
import { api, ApiError } from "@/lib/api";
import { getAccessToken } from "@/lib/session";

export async function POST(request: Request) {
  const token = await getAccessToken();
  if (!token) return new NextResponse(null, { status: 401 });
  if (
    request.headers.get("sec-fetch-site") === "cross-site" ||
    !request.headers.get("content-type")?.startsWith("application/json")
  ) {
    return new NextResponse(null, { status: 403 });
  }
  const input = await request.json().catch(() => null);
  const path =
    input?.action === "publish"
      ? "schedule/slots"
      : input?.action === "close"
        ? "schedule/slots/close"
        : input?.action === "cancel" &&
            typeof input.booking === "string" &&
            /^[\da-f-]{36}$/i.test(input.booking)
          ? `bookings/${input.booking}/cancel`
          : null;
  if (!path) return new NextResponse(null, { status: 400 });
  try {
    return NextResponse.json(
      await api.scheduleChange(token, path, input.data),
      {
        headers: { "Cache-Control": "no-store" },
      },
    );
  } catch (e) {
    if (e instanceof ApiError)
      return NextResponse.json({ detail: e.message }, { status: e.status });
    throw e;
  }
}
