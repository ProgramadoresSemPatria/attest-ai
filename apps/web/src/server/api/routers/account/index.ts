import { router } from "../../trpc";
import { getCandidateName } from "./getCandidateName";
import { saveCandidateName } from "./saveCandidateName";

/** Mirrors FastAPI's `/api/v1/account` routes: the logged-in candidate's own data only. */
export const accountRouter = router({
  getCandidateName,
  saveCandidateName,
});
