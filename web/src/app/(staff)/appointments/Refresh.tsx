"use client";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function Refresh() {
  const router = useRouter();
  useEffect(() => {
    function refresh() {
      if (document.visibilityState === "visible") router.refresh();
    }
    window.addEventListener("focus", refresh);
    const id = setInterval(refresh, 60000);
    return () => {
      window.removeEventListener("focus", refresh);
      clearInterval(id);
    };
  }, [router]);
  return null;
}
