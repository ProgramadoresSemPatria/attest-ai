"use client";

import { useState } from "react";

import type { ChallengePart } from "@/schemas/assessment";
import { clearDrafts, type Drafts, readDrafts, writeDrafts } from "@/utils/challengeDrafts";

/**
 * Each part's code, in memory and in this browser (BR-020). Mount it only once the challenge has loaded:
 * it reads the stored drafts when it starts.
 */
export function useDrafts(sessionId: string, parts: ChallengePart[]) {
  const [drafts, setDrafts] = useState<Drafts>(() => readDrafts(sessionId, parts));

  function setDraft(number: number, code: string) {
    const next = { ...drafts, [number]: code };
    setDrafts(next);
    writeDrafts(sessionId, next);
  }

  return { drafts, setDraft, clear: () => clearDrafts(sessionId) };
}
