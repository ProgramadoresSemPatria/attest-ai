import type { Account } from "@/schemas/auth";

export type HomeView = "dashboard" | "landing";

/**
 * What `/` shows. The session decides: an account gets the dashboard, no session gets the landing. While the
 * check has no answer (loading, or the API is down) the session cookie is the hint, so a visitor without one
 * sees the landing at once and a logged-in candidate does not see it flash. The hint never opens anything:
 * the dashboard shows account data only once the session answered.
 */
export function homeView(account: Account | null | undefined, hasSessionCookie: boolean): HomeView {
  if (account === undefined) return hasSessionCookie ? "dashboard" : "landing";
  return account ? "dashboard" : "landing";
}
