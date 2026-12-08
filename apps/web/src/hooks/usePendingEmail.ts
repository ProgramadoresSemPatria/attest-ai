"use client";

import { useSyncExternalStore } from "react";

import { getPendingEmail, subscribePendingEmail } from "@/utils/pendingEmail";

/** undefined until hydrated (storage is unknown on the server), then the e-mail or null. */
function serverSnapshot(): string | null | undefined {
  return undefined;
}

/** Reads storage only on the client, after hydration, so the server and first render agree. */
export function usePendingEmail(): string | null | undefined {
  return useSyncExternalStore(subscribePendingEmail, getPendingEmail, serverSnapshot);
}
