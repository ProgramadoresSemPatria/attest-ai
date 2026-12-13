import { z } from "zod";

import { STORAGE_KEYS } from "@/constants/storageKeys";
import type { ChallengePart } from "@/schemas/assessment";

/**
 * Each part's code while the challenge time runs, kept in this browser's localStorage so moving between parts
 * or reloading keeps it (BR-020). A draft is never graded and never sent before the submission; it is cleared
 * after it. Storage may be full or blocked (private windows): then drafts live only in the page's memory.
 */
const DraftsSchema = z.record(z.string(), z.string());

export type Drafts = Record<number, string>;

function storageKey(sessionId: string) {
  return `${STORAGE_KEYS.CHALLENGE_DRAFTS}:${sessionId}`;
}

/** The stored drafts, or the starter code for a part with none; anything unreadable is ignored. */
export function readDrafts(sessionId: string, parts: ChallengePart[]): Drafts {
  let stored: Record<string, string> = {};
  try {
    const raw = window.localStorage.getItem(storageKey(sessionId));
    const value: unknown = raw === null ? null : JSON.parse(raw);
    const parsed = DraftsSchema.safeParse(value);
    if (parsed.success) stored = parsed.data;
  } catch {
    // Blocked storage or a broken value: start from the starter code.
  }
  return Object.fromEntries(parts.map((part) => [part.number, stored[String(part.number)] ?? part.starterCode]));
}

export function writeDrafts(sessionId: string, drafts: Drafts) {
  try {
    window.localStorage.setItem(storageKey(sessionId), JSON.stringify(drafts));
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

/** A part is answered when its code is not blank and differs from its starter code (BR-006). */
export function isPartAnswered(part: ChallengePart, code: string) {
  const trimmed = code.trim();
  return trimmed !== "" && trimmed !== part.starterCode.trim();
}
