import { router } from "../../trpc";
import { getHealth } from "./getHealth";

export const systemRouter = router({
  getHealth,
});
