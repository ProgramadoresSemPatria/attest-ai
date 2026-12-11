import { router } from "../../trpc";
import { getChallenge } from "./getChallenge";
import { submitSolution } from "./submitSolution";

/** The assessment screens' calls. */
export const assessmentRouter = router({
  getChallenge,
  submitSolution,
});
