import type { QueryClient, QueryKey } from "@tanstack/react-query";

import type { Account } from "@/schemas/auth";

/**
 * Writes the session a login or an e-mail confirmation just opened. A session check still in flight was sent
 * before this session existed: left running, its "no session" lands after this write and undoes it, and the
 * login page sends a logged-in person back to /login. So the check is cancelled first.
 */
export async function replaceSession(queryClient: QueryClient, queryKey: QueryKey, account: Account): Promise<void> {
  await queryClient.cancelQueries({ queryKey });
  queryClient.setQueryData(queryKey, account);
}
