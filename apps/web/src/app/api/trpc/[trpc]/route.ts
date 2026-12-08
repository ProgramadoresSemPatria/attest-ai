import { fetchRequestHandler } from "@trpc/server/adapters/fetch";

import { forwardedHeaders } from "@/services/api/config";
import { appRouter } from "@/services/trpc/routers/_app";

/**
 * The browser's only typed door to FastAPI (ADR 0005). Session cookies ride in with the request
 * and the ones FastAPI sets ride back out; this app never reads or stores a token itself.
 */
async function handler(req: Request): Promise<Response> {
  const setCookies: string[] = [];

  const response = await fetchRequestHandler({
    endpoint: "/api/trpc",
    req,
    router: appRouter,
    createContext: () => ({ forwardHeaders: forwardedHeaders(req.headers), setCookies }),
    // Expected answers (401, 429, 503...) are not logged; never logs cookies or bodies.
    onError: ({ path, error }) => {
      if (error.code === "INTERNAL_SERVER_ERROR") {
        console.error(`tRPC ${path ?? "<unknown>"} failed: ${error.message}`);
      }
    },
  });

  // One append per cookie (joined into one header they break), each only once per batch.
  for (const cookie of new Set(setCookies)) response.headers.append("set-cookie", cookie);
  // Answers depend on the session: never stored by a browser, proxy or CDN cache.
  response.headers.set("cache-control", "private, no-store");
  return response;
}

export { handler as GET, handler as POST };
