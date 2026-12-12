import { router } from "../../trpc";
import { answerQuestion } from "./answerQuestion";
import { getChallenge } from "./getChallenge";
import { getInterview } from "./getInterview";
import { submitSolution } from "./submitSolution";

/** The assessment screens' calls. */
export const assessmentRouter = router({
  getChallenge,
  submitSolution,
  getInterview,
  answerQuestion,
});