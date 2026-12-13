import { router } from "../../trpc";
import { issueCertificate } from "./issueCertificate";
import { listMine } from "./listMine";

/** The logged-in candidate's certificates. Public verification is not here: it needs no login. */
export const certificateRouter = router({
  issueCertificate,
  listMine,
});
