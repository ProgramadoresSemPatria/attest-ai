import type { z } from "zod";

import { callApi } from "./client";
import { getRedis } from "./redis";

const KEY_PREFIX = "web:cache:GET:";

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
