"use client";

import { type ClipboardEvent, useCallback, useEffect, useRef } from "react";

import {
  type ChallengeTelemetry,
  TELEMETRY_COUNT_MAX,
  TELEMETRY_SECONDS_MAX,
  TELEMETRY_SNIPPET_MAX_CHARS,
  TELEMETRY_SNIPPETS_MAX,
} from "@/schemas/assessment";

function clampInt(value: number, max: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(max, Math.floor(value)));
}

/**
 * Records challenge telemetry in memory without blocking editing or submission (BR-005):
 * paste count, pasted snippets (at most 20, up to 2000 chars each), tab switches and elapsed seconds.
 */
export function useChallengeTelemetry() {
  const startedAtRef = useRef<number | null>(null);
  const pasteCountRef = useRef(0);
  const snippetsRef = useRef<string[]>([]);

  useEffect(() => {
    startedAtRef.current = Date.now();
  }, []);

  const recordPaste = useCallback((event: ClipboardEvent<HTMLElement>) => {
    pasteCountRef.current = clampInt(pasteCountRef.current + 1, TELEMETRY_COUNT_MAX);
    try {
      const text = event.clipboardData?.getData("text/plain") ?? "";
      if (text.length > 0 && snippetsRef.current.length < TELEMETRY_SNIPPETS_MAX) {
        snippetsRef.current.push(text.slice(0, TELEMETRY_SNIPPET_MAX_CHARS));
      }
    } catch {
      // Clipboard access failure never blocks editing or submission.
    }
  }, []);

  const snapshot = useCallback((tabSwitches: number): ChallengeTelemetry => {
    const elapsedSeconds = startedAtRef.current === null ? 0 : (Date.now() - startedAtRef.current) / 1000;
    return {
      paste_count: clampInt(pasteCountRef.current, TELEMETRY_COUNT_MAX),
      pasted_snippets: snippetsRef.current.slice(0, TELEMETRY_SNIPPETS_MAX),
      tab_switches: clampInt(tabSwitches, TELEMETRY_COUNT_MAX),
      time_spent_seconds: clampInt(elapsedSeconds, TELEMETRY_SECONDS_MAX),
    };
  }, []);

  return { recordPaste, snapshot };
}
