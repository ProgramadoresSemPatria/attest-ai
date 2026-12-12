import { router } from "../../trpc";
import { answerQuestion } from "./answerQuestion";
import { getChallenge } from "./getChallenge";
import { getInterview } from "./getInterview";
import { getReport } from "./getReport";
import { submitSolution } from "./submitSolution";

/** The assessment screens' calls. */
export const assessmentRouter = router({
  answerQuestion,
  getChallenge,
  getInterview,
  getReport,
  submitSolution,
});
