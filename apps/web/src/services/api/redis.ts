import "server-only";

import Redis from "ioredis";

/**
 * The web server's Redis connection, used only for the public read cache (see `cache.ts`). It may
 * share the API's Redis: every key the web writes starts with `web:`, which the API never uses.
 * Optional: without `REDIS_URL` the cache is off and every read goes to FastAPI.
 */
let client: Redis | null = null;

export function getRedis(): Redis | null {
  if (client) return client;
  const url = process.env.REDIS_URL;
  if (!url) return null;

  client = new Redis(url, {
    connectTimeout: 2_000,
    commandTimeout: 500,
    maxRetriesPerRequest: 1,
    enableOfflineQueue: false,
  });
  // Without a listener a dropped socket becomes an unhandled error. The message never has the URL.
  client.on("error", (error: Error) => console.error(`Web cache Redis error: ${error.name}`));
  return client;
}
