import { accountRouter } from "./routers/account";
import { assessmentRouter } from "./routers/assessment";
import { authRouter } from "./routers/auth";
import { certificateRouter } from "./routers/certificate";
import { systemRouter } from "./routers/system";
import { router } from "./trpc";

export const appRouter = router({
  account: accountRouter,
  assessment: assessmentRouter,
  auth: authRouter,
  certificate: certificateRouter,
  system: systemRouter,
});

export type AppRouter = typeof appRouter;
