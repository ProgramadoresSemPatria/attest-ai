"use client";

import { useEffect, useState } from "react";

/**
 * Milliseconds left until `deadline` (an ISO time FastAPI set), read from the clock once a second, never below
 * zero; null without a deadline, or before the first tick in the browser (the server renders no time). The
 * clock is the browser's: what counts is FastAPI's own check on submission (BR-017).
 */
export function useTimeLeft(deadline: string | null): number | null {
  const [now, setNow] = useState<number | null>(null);

  useEffect(() => {
    if (deadline === null) return;
    const tick = () => setNow(Date.now());
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [deadline]);

  if (deadline === null || now === null) return null;
  return Math.max(0, Date.parse(deadline) - now);
}
