import { router } from "../../trpc";
import { answerQuestion } from "./answerQuestion";
import { getChallenge } from "./getChallenge";
import { getInterview } from "./getInterview";
import { startAssessment } from "./startAssessment";
import { submitSolution } from "./submitSolution";

/** The assessment screens' calls. */
export const assessmentRouter = router({
  answerQuestion,
  getChallenge,
  getInterview,
  startAssessment,
  submitSolution,
});
