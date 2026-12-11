import { router } from "../../trpc";
import { getChallenge } from "./getChallenge";

/** The assessment screens' calls. */
export const assessmentRouter = router({
  getChallenge,
});