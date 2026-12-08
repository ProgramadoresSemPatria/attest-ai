"use client";

import { createTRPCClient, httpBatchLink, routerType } from "@trpc/client";
import { createTRPCContext } from "@trpc/tanstack-react-query";

import type { AppRouter } from "@/server/api/root";

/** Typed hooks for the BFF's tRPC router; only its type reaches the browser bundle. */
export const { TRPCProvider, useTRPC, useTRPCClient } = createTRPCContext({
  router: routerType<AppRouter>(),
});

/** Same-origin calls: session cookies ride along and the browser never sees FastAPI's address. */
export function makeTRPCClient() {
  return createTRPCClient({
    router: routerType<AppRouter>(),
    links: [httpBatchLink({ url: "/api/trpc" })],
  });
}
