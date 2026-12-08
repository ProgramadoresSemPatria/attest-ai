import { z } from "zod";
import { getPublic } from "@/services/api/cache";
import { publicProcedure, router } from "../init";

const ApiHealthSchema = z.object({ status: z.literal("ok") });

export const HealthSchema = z.object({ status: z.enum(["ok", "unavailable"]) });
export type Health = z.infer<typeof HealthSchema>;

const HEALTH_TTL_SECONDS = 10;

export const systemRouter = router({
  // Cached in Redis for seconds: a status badge polled by many visitors costs FastAPI one call.
  health: publicProcedure.output(HealthSchema).query(async (): Promise<Health> => {
    try {
      await getPublic("/health", ApiHealthSchema, HEALTH_TTL_SECONDS);
      return { status: "ok" };
    } catch {
      return { status: "unavailable" };
    }
  }),
});
