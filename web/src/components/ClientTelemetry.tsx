"use client";

import { useEffect } from "react";

type EventKind = "js_error" | "unhandled_rejection";
const lastError = new Map<EventKind, number>();

async function send(event: EventKind) {
  const now = Date.now();
  if (now - (lastError.get(event) ?? 0) < 10_000) return;
  lastError.set(event, now);
  try {
    const result = await fetch("/api/telemetry", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event }),
      signal: AbortSignal.timeout(4000),
    });
    return result.ok;
  } catch {
    return false;
  }
}

export function ClientTelemetry() {
  useEffect(() => {
    const error = () => { void send("js_error"); };
    const rejection = () => { void send("unhandled_rejection"); };
    window.addEventListener("error", error);
    window.addEventListener("unhandledrejection", rejection);
    return () => {
      window.removeEventListener("error", error);
      window.removeEventListener("unhandledrejection", rejection);
    };
  }, []);
  return null;
}
