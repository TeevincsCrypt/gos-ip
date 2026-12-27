"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError, message, post } from "@/lib/api";
import type { Investigation } from "@/lib/types";

export function DemoButton({ className = "btn-quiet" }: { className?: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <span className="inline-flex flex-col gap-1">
      <button className={className} disabled={busy} onClick={async () => {
        setBusy(true);
        setError(null);
        try {
          router.push(`/investigations/${(await post<Investigation>("/demo")).id}`);
        } catch (e) {
          if (e instanceof ApiError && e.status === 401) return router.push("/signin");
          setError(message(e));
          setBusy(false);
        }
      }}>{busy ? "Starting…" : "Run the demo investigation"}</button>
      {error && <span role="alert" className="text-sm text-contra">{error}</span>}
    </span>
  );
}
