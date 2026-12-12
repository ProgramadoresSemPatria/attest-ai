import { router } from "../../trpc";
import { answerQuestion } from "./answerQuestion";
import { getChallenge } from "./getChallenge";
import { getInterview } from "./getInterview";
import { getResults } from "./getResults";
import { requestFeedback } from "./requestFeedback";
import { requestReport } from "./requestReport";
import { submitSolution } from "./submitSolution";

/** The assessment screens' calls. */
export const assessmentRouter = router({
  getChallenge,
  submitSolution,
  getInterview,
  answerQuestion,
  getResults,
  requestReport,
  requestFeedback,
});
