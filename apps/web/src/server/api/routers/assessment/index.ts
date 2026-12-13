import { router } from "../../trpc";
import { abandonAssessment } from "./abandonAssessment";
import { answerQuestion } from "./answerQuestion";
import { askQuestion } from "./askQuestion";
import { getChallenge } from "./getChallenge";
import { getInterview } from "./getInterview";
import { getOverview } from "./getOverview";
import { getResults } from "./getResults";
import { requestFeedback } from "./requestFeedback";
import { requestReport } from "./requestReport";
import { runPart } from "./runPart";
import { startAssessment } from "./startAssessment";
import { submitSolution } from "./submitSolution";

/** The assessment screens' calls. */
export const assessmentRouter = router({
  getOverview,
  startAssessment,
  getChallenge,
  submitSolution,
  runPart,
  getInterview,
  answerQuestion,
  askQuestion,
  getResults,
  requestReport,
  requestFeedback,
  abandonAssessment,
});
