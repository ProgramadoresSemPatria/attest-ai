import { router } from "../../trpc";
import { issueCertificate } from "./issueCertificate";

/** The logged-in candidate's certificates. Public verification is not here: it needs no login. */
export const certificateRouter = router({
  issueCertificate,
});
