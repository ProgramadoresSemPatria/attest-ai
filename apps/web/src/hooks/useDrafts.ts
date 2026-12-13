"use client";

import { useState } from "react";

import type { ChallengePart } from "@/schemas/assessment";
import { clearDrafts, readDrafts, writeDrafts } from "@/utils/challengeDrafts";

/**
 * Each part's code, in part order, in memory and in this browser (BR-020). Mount it only once the challenge
 * has loaded: it reads the stored drafts when it starts.
 */
export function useDrafts(sessionId: string, parts: ChallengePart[]) {
  const [codes, setCodes] = useState(() => readDrafts(sessionId, parts));

  function setCode(index: number, code: string) {
    const next = codes.map((value, at) => (at === index ? code : value));
    setCodes(next);
    writeDrafts(sessionId, parts, next);
  }

  return { codes, setCode, clear: () => clearDrafts(sessionId) };
}
