"use client";

import type { QueryClient } from "@tanstack/react-query";
import { QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";

import { Toaster } from "@/components/ui/sonner";
import { makeTRPCClient, TRPCProvider } from "@/trpc/client";
import { makeQueryClient } from "@/trpc/queryClient";

let browserQueryClient: QueryClient | undefined;

function getQueryClient() {
  if (typeof window === "undefined") {
    // Server: always a new client, so requests never share cached data.
    return makeQueryClient();
  }
  // Browser: one client for the whole session.
  browserQueryClient ??= makeQueryClient();
  return browserQueryClient;
}

/** Everything client-side the whole app shares: TanStack Query, the tRPC client and the toasts. */
export function Providers({ children }: { children: ReactNode }) {
  const queryClient = getQueryClient();
  const [trpcClient] = useState(makeTRPCClient);
  return (
    <QueryClientProvider client={queryClient}>
      <TRPCProvider trpcClient={trpcClient} queryClient={queryClient}>
        {children}
        {/* The app has only the dark theme; without this the toasts would follow the OS. */}
        <Toaster theme="dark" />
      </TRPCProvider>
    </QueryClientProvider>
  );
}
