import { router } from "../../trpc";
import { getChallenge } from "./getChallenge";
import { getReport } from "./getReport";
import { getResults } from "./getResults";
import { requestFeedback } from "./requestFeedback";
import { requestReport } from "./requestReport";
import { submitSolution } from "./submitSolution";

/** The assessment screens' calls. */
export const assessmentRouter = router({
  getChallenge,
  getReport,
  submitSolution,
  getResults,
  requestReport,
  requestFeedback,
});
