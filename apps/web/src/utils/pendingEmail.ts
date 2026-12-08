import { STORAGE_KEYS } from "@/constants/storageKeys";

/**
 * The e-mail typed on a form, kept only until the code page uses it. It lives in sessionStorage,
 * never in the URL, so it stays out of history, logs and Referer headers.
 */

const listeners = new Set<() => void>();

function notify() {
  for (const listener of listeners) listener();
}

export function getPendingEmail(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(STORAGE_KEYS.PENDING_EMAIL);
  } catch {
    return null;
  }
}

export function setPendingEmail(email: string): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(STORAGE_KEYS.PENDING_EMAIL, email);
  } catch {
    // Storage can be full or blocked; the code page then asks for the e-mail again.
  }
  notify();
}

export function clearPendingEmail(): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(STORAGE_KEYS.PENDING_EMAIL);
  } catch {
    // Nothing to clean up when storage is unavailable.
  }
  notify();
}

/** Same-tab changes only: sessionStorage is per tab, so no other tab can change it. */
export function subscribePendingEmail(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
