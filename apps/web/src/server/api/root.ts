import { accountRouter } from "./routers/account";
import { authRouter } from "./routers/auth";
import { certificateRouter } from "./routers/certificate";
import { systemRouter } from "./routers/system";
import { router } from "./trpc";

export const appRouter = router({
  account: accountRouter,
  auth: authRouter,
  certificate: certificateRouter,
  system: systemRouter,
});

export type AppRouter = typeof appRouter;
