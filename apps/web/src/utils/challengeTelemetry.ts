import { z } from "zod";

import { STORAGE_KEYS } from "@/constants/storageKeys";
import {
  type ChallengeTelemetry,
  PASTED_SNIPPET_MAX_CHARS,
  PASTED_SNIPPETS_MAX,
  TELEMETRY_COUNT_MAX,
  TIME_SPENT_MAX_SECONDS,
} from "@/schemas/assessment";

/**
 * What the browser records while the challenge is open (BR-005), kept in this browser's localStorage so a reload
 * keeps it, and cleared after the submission, like the drafts. `startedAt` is when this browser first opened the
 * challenge (milliseconds since the epoch). Storage may be full or blocked: then it lives only in the page's
 * memory. Forgeable by design: the server treats it as a hint for the interview, never as proof.
 */
const TelemetryRecordSchema = z.object({
  startedAt: z.number(),
  pasteCount: z.int().min(0),
  pastedSnippets: z.array(z.string()),
  tabSwitches: z.int().min(0),
});

export type TelemetryRecord = z.infer<typeof TelemetryRecordSchema>;

function storageKey(sessionId: string) {
  return `${STORAGE_KEYS.CHALLENGE_TELEMETRY}:${sessionId}`;
}

/** The stored record, or a new one starting now (stored at once, so the time counts from the first opening). */
export function readTelemetry(sessionId: string, now: number): TelemetryRecord {
  try {
    const raw = window.localStorage.getItem(storageKey(sessionId));
    const value: unknown = raw === null ? null : JSON.parse(raw);
    const parsed = TelemetryRecordSchema.safeParse(value);
    if (parsed.success) return parsed.data;
  } catch {
    // Blocked storage or a broken value: start again.
  }
  const fresh: TelemetryRecord = { startedAt: now, pasteCount: 0, pastedSnippets: [], tabSwitches: 0 };
  writeTelemetry(sessionId, fresh);
  return fresh;
}

export function writeTelemetry(sessionId: string, record: TelemetryRecord) {
  try {
    window.localStorage.setItem(storageKey(sessionId), JSON.stringify(record));
  } catch {
    // Full or blocked storage: the record stays in the page's memory only.
  }
}

export function clearTelemetry(sessionId: string) {
  try {
    window.localStorage.removeItem(storageKey(sessionId));
  } catch {
    // Nothing was stored.
  }
}

/**
 * One more paste. Its text is kept, cut to FastAPI's length, unless it is only blank; past the snippet limit the
 * shortest kept one gives way to a longer one, so a run of small pastes cannot push a large one out.
 */
export function withPaste(record: TelemetryRecord, text: string): TelemetryRecord {
  const pasteCount = Math.min(record.pasteCount + 1, TELEMETRY_COUNT_MAX);
  const snippet = text.slice(0, PASTED_SNIPPET_MAX_CHARS);
  if (snippet.trim() === "") return { ...record, pasteCount };
  const kept = [...record.pastedSnippets, snippet];
  if (kept.length > PASTED_SNIPPETS_MAX) {
    const shortest = kept.reduce((at, value, index) => (value.length < (kept[at]?.length ?? 0) ? index : at), 0);
    kept.splice(shortest, 1);
  }
  return { ...record, pasteCount, pastedSnippets: kept };
}

/** The page was left: another tab, another window over it, or the browser minimized. */
export function withTabSwitch(record: TelemetryRecord): TelemetryRecord {
  return { ...record, tabSwitches: Math.min(record.tabSwitches + 1, TELEMETRY_COUNT_MAX) };
}

/** What goes with the submission, within FastAPI's limits so nothing is dropped. */
export function toTelemetry(record: TelemetryRecord, now: number): ChallengeTelemetry {
  const seconds = Math.round((now - record.startedAt) / 1000);
  return {
    pasteCount: Math.min(record.pasteCount, TELEMETRY_COUNT_MAX),
    pastedSnippets: record.pastedSnippets
      .slice(0, PASTED_SNIPPETS_MAX)
      .map((snippet) => snippet.slice(0, PASTED_SNIPPET_MAX_CHARS)),
    tabSwitches: Math.min(record.tabSwitches, TELEMETRY_COUNT_MAX),
    timeSpentSeconds: Math.min(Math.max(seconds, 0), TIME_SPENT_MAX_SECONDS),
  };
}
