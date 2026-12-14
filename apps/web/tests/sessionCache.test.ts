// The session written by a login or an e-mail confirmation must survive a session check that was sent before
// it and answers after it. Reproduced deterministically with a real QueryClient: the check's answer is held
// until the write is done, then released as "no session" (null), as FastAPI answered it before the cookie
// existed.
import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { QueryClient } from "@tanstack/react-query";

import type { Account } from "@/schemas/auth";
import { replaceSession } from "@/utils/sessionCache";

const SESSION_KEY = [["auth", "getSession"], { type: "query" }];
const ACCOUNT: Account = { id: "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c", email: "candidate@example.com", emailVerified: true, hasPassword: true };

/** A session check in flight whose answer the test releases: null, the answer from before the login. */
function sessionCheckInFlight(queryClient: QueryClient): { answerNoSession: () => Promise<void> } {
  let answer: (value: Account | null) => void = () => undefined;
  const answered = new Promise<Account | null>((resolve) => {
    answer = resolve;
  });
  const fetching = queryClient.prefetchQuery({ queryKey: SESSION_KEY, queryFn: () => answered });
  return {
    answerNoSession: async () => {
      answer(null);
      await fetching;
    },
  };
}

describe("replaceSession", () => {
  it("reproduces the race without it: a plain write is undone by the earlier check's late answer", async () => {
    const queryClient = new QueryClient();
    const check = sessionCheckInFlight(queryClient);
    queryClient.setQueryData(SESSION_KEY, ACCOUNT);
    await check.answerNoSession();
    assert.equal(queryClient.getQueryData(SESSION_KEY), null);
  });

  it("keeps the new session when the earlier check answers after the write", async () => {
    const queryClient = new QueryClient();
    const check = sessionCheckInFlight(queryClient);
    await replaceSession(queryClient, SESSION_KEY, ACCOUNT);
    await check.answerNoSession();
    assert.deepEqual(queryClient.getQueryData(SESSION_KEY), ACCOUNT);
  });

  it("writes the session when no check is in flight", async () => {
    const queryClient = new QueryClient();
    await replaceSession(queryClient, SESSION_KEY, ACCOUNT);
    assert.deepEqual(queryClient.getQueryData(SESSION_KEY), ACCOUNT);
  });

  it("lets a later session check run and replace it (a logout or an expired session still shows)", async () => {
    const queryClient = new QueryClient();
    await replaceSession(queryClient, SESSION_KEY, ACCOUNT);
    await queryClient.fetchQuery({ queryKey: SESSION_KEY, queryFn: () => null, staleTime: 0 });
    assert.equal(queryClient.getQueryData(SESSION_KEY), null);
  });
});
