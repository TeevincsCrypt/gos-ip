"use client";
import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError, get, message } from "./api";

/** Loads a path, optionally polling, and sends signed-out users to sign in. */
export function useLoad<T>(path: string, pollMs?: (data: T) => number | null) {
  const router = useRouter();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      let next = pollMs ? 5000 : null;
      try {
        const d = await get<T>(path);
        if (!live) return;
        setData(d);
        setError(null);
        next = pollMs?.(d) ?? null;
      } catch (e) {
        if (!live) return;
        if (e instanceof ApiError && e.status === 401) return router.replace("/signin");
        if (e instanceof ApiError && e.status === 404) next = null;
        setError(message(e));
      }
      if (next) timer = setTimeout(tick, next);
    };
    tick();
    return () => { live = false; clearTimeout(timer); };
    // pollMs is a pure function of the data and is expected to be defined inline
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, version, router]);

  return { data, error, reload };
}
