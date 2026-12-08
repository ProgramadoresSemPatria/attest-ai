import { authRouter } from "./routers/auth";
import { systemRouter } from "./routers/system";
import { router } from "./trpc";

export const appRouter = router({
  auth: authRouter,
  system: systemRouter,
});

export type AppRouter = typeof appRouter;
