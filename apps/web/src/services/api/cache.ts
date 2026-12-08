import type { z } from "zod";

import { callApi } from "./client";
import { getRedis } from "./redis";

const KEY_PREFIX = "web:cache:GET:";

/**
 * Read-through Redis cache for FastAPI GETs that are the same for every visitor (health, and later
 * the certificate summary, immutable once issued: BR-008, BR-009). Shared by every web instance.
 *
 * Safe by construction: the call goes out with no cookie and no forwarded header, so a logged-in
 * answer can never be stored. Fails open, because the data is public and not critical: Redis down,
 * slow or holding a value that no longer matches the schema means a plain call to FastAPI.
 * Only successful answers are stored; an error is never cached.
 */
export async function getPublic<T>(
  path: `/${string}`,
  schema: z.ZodType<T>,
  ttlSeconds: number,
): Promise<T> {
  const redis = getRedis();
  const key = KEY_PREFIX + path;

  if (redis) {
    try {
      const raw = await redis.get(key);
      if (raw !== null) {
        const cached = schema.safeParse(JSON.parse(raw));
        if (cached.success) return cached.data;
      }
    } catch {
      // Cache unavailable or corrupt: read from FastAPI.
    }
  }

  const value = await callApi({ forwardHeaders: new Headers(), setCookies: [] }, { method: "GET", path, schema });

  if (redis) {
    try {
      await redis.set(key, JSON.stringify(value), "EX", ttlSeconds);
    } catch {
      // Not stored this time; the next read tries again.
    }
  }
  return value;
}
