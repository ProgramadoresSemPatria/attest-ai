import { z } from "zod";

import { STORAGE_KEYS } from "@/constants/storageKeys";
import type { ChallengePart } from "@/schemas/assessment";

/**
 * Each part's code while the challenge time runs, kept in this browser's localStorage so moving between parts
 * or reloading keeps it (BR-020). A draft is never graded and never sent before the submission; it is cleared
 * after it. Storage may be full or blocked (private windows): then drafts live only in the page's memory.
 * Stored by part number, so a draft never lands in another part.
 */
const StoredDraftsSchema = z.record(z.string(), z.string());

function storageKey(sessionId: string) {
  return `${STORAGE_KEYS.CHALLENGE_DRAFTS}:${sessionId}`;
}

/** Each part's stored draft, in part order, or its starter code when there is none; anything unreadable is ignored. */
export function readDrafts(sessionId: string, parts: ChallengePart[]): string[] {
  let stored: Record<string, string> = {};
  try {
    const raw = window.localStorage.getItem(storageKey(sessionId));
    const value: unknown = raw === null ? null : JSON.parse(raw);
    const parsed = StoredDraftsSchema.safeParse(value);
    if (parsed.success) stored = parsed.data;
  } catch {
    // Blocked storage or a broken value: start from the starter code.
  }
  return parts.map((part) => stored[String(part.number)] ?? part.starterCode);
}

export function writeDrafts(sessionId: string, parts: ChallengePart[], codes: string[]) {
  const byNumber = Object.fromEntries(parts.map((part, index) => [part.number, codes[index] ?? ""]));
  try {
    window.localStorage.setItem(storageKey(sessionId), JSON.stringify(byNumber));
  } catch {
    // Full or blocked storage: the draft stays in the page's memory only.
  }
}

export function clearDrafts(sessionId: string) {
  try {
    window.localStorage.removeItem(storageKey(sessionId));
  } catch {
    // Nothing was stored.
  }
}
